"""Local audio processing. No device discovery or recording on import."""
from pathlib import Path
from queue import Empty, Full, Queue, SimpleQueue
from threading import Event, Thread

import numpy as np
import soundfile as sf
import soxr

RATE = 48000


def open_audio(path):
    path = Path(path)
    # The library filters by extension, but downloads can have the wrong suffix.
    if path.suffix.lower() not in (".mp3", ".wav"):
        raise ValueError("Select MP3 or WAV")
    audio = sf.SoundFile(path)
    if (audio.format not in ("MP3", "WAV", "WAVEX", "RF64") or audio.channels not in (1, 2)
            or not 0 < audio.samplerate <= 768000):
        audio.close()
        raise ValueError("Expected mono or stereo MP3 or WAV")
    return audio


def decode(path):
    """Bounded eager decoding for legacy imported clips."""
    with open_audio(path) as audio:
        rate = audio.samplerate
        samples = audio.read(rate * 60 + 1, dtype="float32", always_2d=True)
    if not 0 < len(samples) <= rate * 60 or not np.isfinite(samples).all():
        raise ValueError("Choose a valid clip up to 60 seconds long")
    if rate != RATE:
        samples = soxr.resample(samples, rate, RATE, quality="HQ")
    return np.repeat(samples, 2, axis=1) if samples.shape[1] == 1 else samples


class LibraryStream:
    """Read ahead on a worker. The output callback never reads a file or waits for data."""

    def __init__(self, path):
        self.queue = Queue(maxsize=4)
        self.closed = Event()
        self.error = False
        self.done = False
        self.played = 0
        self.offset = 0
        self.block = None
        self.audio = open_audio(path)
        try:
            self.total = round(self.audio.frames * RATE / self.audio.samplerate)
            self.blocks = self._blocks()
            self.block = next(self.blocks, None)
            if self.block is None:
                raise ValueError("Empty clip")
            Thread(target=self._read, args=(len(self.block),), daemon=True, name="Audio read ahead").start()
        except Exception:
            self.audio.close()
            raise

    def _blocks(self):
        rate = self.audio.samplerate
        converter = soxr.ResampleStream(rate, RATE, self.audio.channels) if rate != RATE else None
        frames = max(1, rate // 4)
        while not self.closed.is_set():
            data = self.audio.read(frames, dtype="float32", always_2d=True)
            last = len(data) < frames
            if not np.isfinite(data).all():
                raise ValueError("Invalid samples")
            if converter:
                data = converter.resample_chunk(data, last=last)
            if len(data):
                yield data
            if last:
                break

    def _read(self, frames):
        try:
            for block in self.blocks:
                frames += len(block)
                while not self.closed.is_set():
                    try:
                        self.queue.put(block, timeout=.05)
                        break
                    except Full:
                        continue
        except (ValueError, RuntimeError, OSError):
            self.error = True
        finally:
            # VBR metadata can be approximate. Use the actual decoded count near the end.
            self.total = frames
            self.audio.close()
            self.done = True

    def render(self, out, gain):
        pos = 0
        while pos < len(out):
            if self.block is None:
                done = self.done
                try:
                    self.block = self.queue.get_nowait()
                    self.offset = 0
                except Empty:
                    return done
            n = min(len(out)-pos, len(self.block)-self.offset)
            np.multiply(self.block[self.offset:self.offset+n], gain, out=out[pos:pos+n])
            self.played += n
            self.offset += n
            pos += n
            if self.offset == len(self.block):
                self.block = None
        return False


class Mixer:
    """One playback voice. Only the audio thread owns the cursor."""

    def __init__(self):
        self.commands = SimpleQueue()
        self.clip = None
        self.cursor = 0
        self.stream = None

    def play(self, pcm, gain=None):
        if self.stream is not None:
            self.stream.closed.set()
        self.stream = pcm if isinstance(pcm, LibraryStream) else None
        self.commands.put((pcm, gain))

    def stop(self):
        self.play(None)

    def render(self, mic, output, monitor, voice_gain=1.0, clip_gain=0.65):
        """Fill stereo buffers. Monitor hears only the clip."""
        while True:
            try:
                self.clip, self.gain = self.commands.get_nowait()
                self.cursor = 0
            except Empty:
                break
        monitor.fill(0)
        if isinstance(self.clip, LibraryStream):
            if self.clip.render(monitor, clip_gain if self.gain is None else self.gain):
                self.clip = None
        elif self.clip is not None:
            block = self.clip[self.cursor:self.cursor + len(output)]
            np.multiply(block, clip_gain if self.gain is None else self.gain, out=monitor[:len(block)])
            self.cursor += len(block)
            if self.cursor >= len(self.clip):
                self.clip = None
        np.multiply(mic, voice_gain, out=output)
        output += monitor
        np.clip(output, -1, 1, out=output)
        np.clip(monitor, -1, 1, out=monitor)
