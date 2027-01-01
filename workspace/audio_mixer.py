"""Local audio processing. No device discovery or recording on import."""
from pathlib import Path
from queue import Empty, SimpleQueue

import numpy as np
import soundfile as sf
import soxr

RATE = 48000


def decode(path):
    """Decode a local user-selected clip into bounded stereo float PCM."""
    path = Path(path)
    # The library filters by extension, but downloads can have the wrong suffix.
    if path.suffix.lower() not in (".mp3", ".wav"):
        raise ValueError("Select MP3 or WAV")
    with sf.SoundFile(path) as audio:
        if audio.format not in ("MP3", "WAV", "WAVEX", "RF64") or audio.channels not in (1, 2):
            raise ValueError("Expected mono or stereo MP3 or WAV")
        rate = audio.samplerate
        samples = audio.read(rate * 60 + 1, dtype="float32", always_2d=True)
    if not 0 < len(samples) <= rate * 60 or not np.isfinite(samples).all():
        raise ValueError("Choose a valid clip up to 60 seconds long")
    if rate != RATE:
        samples = soxr.resample(samples, rate, RATE, quality="HQ")
    return np.repeat(samples, 2, axis=1) if samples.shape[1] == 1 else samples


class Mixer:
    """One playback voice. Only the audio thread owns the cursor."""

    def __init__(self):
        self.commands = SimpleQueue()
        self.clip = None
        self.cursor = 0

    def play(self, pcm, gain=None):
        self.commands.put((pcm, gain))

    def stop(self):
        self.commands.put((None, None))

    def render(self, mic, output, monitor, voice_gain=1.0, clip_gain=0.65):
        """Fill stereo buffers. Monitor hears only the clip."""
        while True:
            try:
                self.clip, self.gain = self.commands.get_nowait()
                self.cursor = 0
            except Empty:
                break
        monitor.fill(0)
        if self.clip is not None:
            block = self.clip[self.cursor:self.cursor + len(output)]
            np.multiply(block, clip_gain if self.gain is None else self.gain, out=monitor[:len(block)])
            self.cursor += len(block)
            if self.cursor >= len(self.clip):
                self.clip = None
        np.multiply(mic, voice_gain, out=output)
        output += monitor
        np.clip(output, -1, 1, out=output)
        np.clip(monitor, -1, 1, out=monitor)
