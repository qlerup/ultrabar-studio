"""Local-only audio selections. No path, device index or command comes from Core."""
import audio_library
import hashlib
import re
import secrets
import sys
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path

from flask import jsonify, request


def endpoints(driver):
    devices = dict(microphone=[], output=[], monitor=[])
    for index, info in enumerate(driver.query_devices()):
        host = driver.query_hostapis(info['hostapi'])['name']
        if sys.platform == 'win32' and host != 'Windows WASAPI':
            continue
        name = info['name']
        cable = 'cable' in name.lower()
        for role, eligible in (
            ('microphone', info['max_input_channels'] and not cable),
            ('output', info['max_output_channels'] >= 2 and
             (sys.platform != 'win32' or name.lower().startswith('cable input') and 'vb-audio' in name.lower())),
            ('monitor', info['max_output_channels'] >= 2 and not cable)):
            if eligible:
                digest = hashlib.sha256(f'{host}|{role}|{name}'.encode()).hexdigest()
                devices[role].append(dict(name=name, id=digest, index=index))
    return devices


def register(server):
    import cable_setup
    cable_setup.register(server)
    audio_library.register(server)

    @server.app.get('/api/audio/devices')
    def devices():
        try:
            import sounddevice
            return jsonify(dict(endpoints(sounddevice), windows=sys.platform == 'win32'))
        except Exception:
            return jsonify(error='Audio devices unavailable. Check your drivers and restart Studio.'), 503

    @server.app.post('/api/audio/clips')
    def upload():
        from audio_mixer import decode
        item = request.files.get('clip')
        if not item or not item.filename.lower().endswith('.mp3'):
            return jsonify(error='Select an MP3 file.'), 400
        directory = server.DATA_DIR / 'audio'
        directory.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=directory) as tmp:
            path = Path(tmp) / 'upload.mp3'
            item.save(path)
            if path.stat().st_size > 3000000:
                return jsonify(error='Select an MP3 under 3 MB.'), 400
            try:
                decode(path)
            except (ValueError, RuntimeError, OSError):
                return jsonify(error='Choose a valid MP3 up to 60 seconds long.'), 400
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            path.replace(directory / (digest + '.mp3'))
        label = ''.join(c for c in Path(item.filename).stem if c.isprintable() and c != '|')
        return jsonify(value=digest + '|' + (label.strip()[:48] or 'Clip'))


def resolve(directory, settings, audio):
    try:
        import sounddevice
        devices = endpoints(sounddevice)
    except Exception as exc:
        raise ValueError('Audio devices unavailable. Check your drivers and restart Studio.') from exc

    def selection(role):
        digest = settings[audio[role]]
        if not digest and role != 'output':
            return None
        matches = [d['index'] for d in devices[role] if d['id'] == digest]
        if len(matches) != 1:
            raise ValueError('Reselect audio ' + role + ' in widget settings.')
        return matches[0]

    mic, output, monitor = map(selection, ('microphone','output','monitor'))
    if output == monitor:
        raise ValueError('Choose a different monitor.')
    if 'library' in audio:
        return mic, output, monitor, audio_library.Pages(directory, settings, audio)
    clips = [None]
    for field in audio['clips']:
        digest = settings[field].partition('|')[0]
        if not digest:
            clips.append(None)
            continue
        if not re.fullmatch('[a-f0-9]{64}', digest):
            raise ValueError('Reselect MP3.')
        path = directory / (digest + '.mp3')
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError('Missing MP3. Select it again on this PC.')
        clips.append(path)
    return mic, output, monitor, clips


def preflight(server, specs):
    import studio_contract
    if not any(spec.get('kind') == 'scene' for spec in specs.values()):
        return
    studio_contract.apply_installed_settings(specs, server.store.records())
    outputs = {}
    for spec in specs.values():
        audio = spec.get('_program', {}).get('audio')
        if audio:
            settings = spec['packageSettings']
            mic, output, monitor, clips = resolve(server.DATA_DIR / 'audio', settings, audio)
            identity = mic, monitor, settings[audio['voiceGain']]
            if outputs.setdefault(output, identity) != identity:
                raise ValueError('Use the same microphone, voice gain and monitor for a shared destination.')


class Playback:
    def __init__(self, directory):
        self.directory = directory / 'audio'
        self.stack = ExitStack()
        self.cards = {}
        self.active = {}
        self.current = None
        self.lock = threading.Lock()
        self.error = ''

    def close(self):
        with self.lock:
            for _, mixer, _, _ in self.cards.values():
                mixer.stop()
            self.active.clear()
            self.cards = {}
            self.current = None
            self.stack.close()

    def sync(self, specs, widgets):
        if self.current is not specs:
            self.close()
            self.error = ''
            shared = {}
            for key, spec in specs.items():
                audio = spec.get('_program', {}).get('audio')
                if not audio:
                    continue
                try:
                    self.bind(key, spec['packageSettings'], audio, shared)
                except Exception as exc:
                    self.error = 'Audio unavailable: ' + str(exc)
            self.current = specs
        for key, widget in widgets.items():
            widget.pop('_audioPads', None)
            if key in self.cards:
                with self.lock:
                    pads, _, clips, _ = self.cards[key]
                    if isinstance(clips, audio_library.Pages):
                        pads = clips.pads
                        widget['packageSettings'] = {**widget.get('packageSettings', {}), **clips.labels}
                    widget['_audioPads'] = pads

    def bind(self, key, settings, audio, shared):
        from audio_mixer import Mixer
        from audio_routing import route
        mic, output, monitor, clips = resolve(self.directory, settings, audio)
        # One voice stream per destination, even across profiles.
        identity = (mic, output, monitor, settings[audio['voiceGain']])
        if output not in shared:
            mixer = Mixer()
            self.stack.enter_context(route(mixer, mic, output, monitor, voice_gain=identity[-1]/100))
            shared[output] = identity, mixer
        previous, mixer = shared[output]
        if previous != identity:
            raise ValueError('Use the same microphone, voice gain and monitor for a shared destination.')
        pads = dict(token=secrets.token_hex(16), boxes=[audio['stop'], *audio['clips'].values()])
        with self.lock:
            self.cards[key] = pads, mixer, clips, settings[audio['clipGain']]/100

    def progress(self):
        # Page tokens prevent an old clip from lighting a different pad after navigation.
        result = {}
        with self.lock:
            for mixer, (library, item) in list(self.active.items()):
                stream = mixer.stream
                if stream is None or stream.error or (stream.done and stream.played >= stream.total):
                    if stream and stream.error:
                        self.error = 'Could not finish reading the local audio file.'
                    del self.active[mixer]
                    continue
                if library.progress:
                    for index, visible in enumerate(library.visible, 1):
                        if visible is item:
                            result[library.pads['token']] = dict(index=index, played=stream.played,
                                                                 total=stream.total)
                            break
        return result

    def event(self, event):
        if not isinstance(event, dict) or type(event.get('widgetId')) is not str:
            return
        with self.lock:
            card = self.cards.get(event['widgetId'])
            if not card:
                return
            pads, mixer, clips, gain = card
            index = event.get('index')
            if isinstance(clips, audio_library.Pages):
                pads = clips.pads
            if event.get('audioToken') != pads['token'] or type(index) is not int or not 0 <= index < len(pads['boxes']):
                return
            if not index:
                mixer.stop()
                self.active.pop(mixer, None)
            else:
                from audio_mixer import LibraryStream, decode
                try:
                    path = clips.select(index) if isinstance(clips, audio_library.Pages) else clips[index]
                    if path:
                        if isinstance(clips, audio_library.Pages):
                            mixer.play(LibraryStream(path), gain)
                            self.active[mixer] = clips, clips.visible[index-1]
                        else:
                            mixer.play(decode(path), gain)
                            self.active.pop(mixer, None)
                        self.error = ''
                except (ValueError, RuntimeError, OSError):
                    self.error = 'Could not play clip. Check the file and audio format.'

