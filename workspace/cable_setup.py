"""Launch the independent vendor setup only for an installed package declaration."""
import hashlib
import io
import os
from pathlib import Path
import sys
import tempfile
import threading
from urllib.request import build_opener, HTTPRedirectHandler
import zipfile

from flask import jsonify, request

URL = 'https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack46.zip'
SHA256 = 'bc44e8974191a5a2427d6c979e2dab08dbb09925f3f435dfa2f0ba3e45b6eb90'
EXE = 'VBCABLE_Setup_x64.exe'
SIZE = 1324680
_lock = threading.Lock()


class DirectOnly(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download():
    with build_opener(DirectOnly()).open(URL, timeout=25) as response:
        return response.read(SIZE + 1)


def prepare(raw):
    # Pin all driver files and setup dependencies, not only the executable.
    if len(raw) != SIZE or hashlib.sha256(raw).hexdigest() != SHA256:
        raise ValueError('VB-CABLE download did not match the verified package. Nothing was started.')
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        directory = Path(tempfile.mkdtemp(prefix='UltraBar-VBCABLE-'))
        archive.extractall(directory)
    return directory / EXE


def launch(path):
    # Keep the working directory available while the separate installer runs.
    os.startfile(str(path), 'runas', cwd=str(path.parent))


def register(server):
    @server.app.post('/api/audio/setup')
    def start_cable_setup():
        if sys.platform != 'win32':
            return jsonify(error='VB-CABLE setup requires Windows.'), 400
        body = request.get_json(silent=True)
        if (not isinstance(body, dict) or set(body) != {'packageId','widgetKey','trigger'}
                or any(not isinstance(value, str) or not value for value in body.values())
                or body['trigger'] not in ('firstOpen','manual')):
            return jsonify(error='Invalid dependency request.'), 400
        record = server.store.records().get(body['packageId'] + ':pc', {})
        widget = next((w for w in record.get('widgets', []) if w['id'] == body['widgetKey']), {})
        audio = widget.get('studio', {}).get('program', {}).get('pc', {}).get('audio', {})
        setup = audio.get('setup', {})
        if (setup.get('provider') != 'vb-cable-46' or
                (body['trigger'] == 'firstOpen' and setup.get('trigger') != 'firstOpen')):
            return jsonify(error='This widget has no matching setup request.'), 403
        if not _lock.acquire(blocking=False):
            return jsonify(error='Setup is already starting.'), 409
        try:
            marker = server.DATA_DIR / 'audio' / 'vb-cable-46.requested'
            if body['trigger'] == 'firstOpen' and marker.exists():
                return jsonify(opened=False)
            from local_audio import endpoints
            import sounddevice
            if endpoints(sounddevice)['output']:
                return jsonify(error='The audio destination is already available.'), 409
            try:
                marker.parent.mkdir(parents=True, exist_ok=True)
                try:
                    marker.touch(exist_ok=body['trigger'] == 'manual')
                except FileExistsError:
                    return jsonify(opened=False)
                path = prepare(download())
            except ValueError as exc:
                return jsonify(error=str(exc)), 502
            except (OSError, zipfile.BadZipFile):
                return jsonify(error='Could not download or unpack VB-CABLE. Check your connection and try again.'), 502
            try:
                launch(path)
            except OSError as exc:
                if getattr(exc, 'winerror', None) == 1223:
                    return jsonify(error='Windows setup was cancelled.'), 409
                return jsonify(error='Windows could not open VB-CABLE setup.'), 500
            return jsonify(opened=True)
        finally:
            _lock.release()
