"""Live widget API 1. Companion apps and declarative desktop sources."""
import base64
import hashlib
import json
import math
import re
import threading
import time
import uuid

from flask import jsonify, request
from bambu import protect
from editor import EditError, atomic_json


def binding(records, spec):
    record = records.get(str(spec.get('packageId')) + ':pc', {})
    if record.get('type')=='corebar-widget' and spec.get('kind')=='scene':
        for template in record.get('widgets',[]):
            live = template.get('studio',{}).get('live',{})
            if 'desktop' in live and template['id']==spec.get('widgetKey'):
                return record, live
        return None
    if record.get('type') != 'corebar-app' or not record.get('bundledWidgets'):
        return None
    package = record['android']['packageId']
    if spec.get('companionApp') != package or spec.get('kind') != 'scene':
        return None
    for template in record.get('widgets', []):
        live = template.get('studio', {}).get('live')
        if live and template['id'] == spec.get('widgetKey'):
            return record, live
    return None


def seal(public, secret):
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    key = serialization.load_der_public_key(base64.b64decode(public, validate=True))
    if not isinstance(key, rsa.RSAPublicKey) or key.key_size != 2048:
        raise ValueError('Invalid app key')
    cipher = key.encrypt(secret, padding.OAEP(mgf=padding.MGF1(hashes.SHA1()),
                                               algorithm=hashes.SHA256(), label=None))
    return base64.b64encode(cipher).decode()


def validate_data(data, depth=0):
    if depth > 6:
        raise ValueError('Live data too deep')
    if isinstance(data, dict):
        for name, value in data.items():
            if not re.fullmatch('[a-zA-Z][a-zA-Z0-9_]{0,63}', name):
                raise ValueError('Invalid live property')
            validate_data(value, depth+1)
    elif isinstance(data, list):
        if len(data) > 256:
            raise ValueError('Too many live items')
        for value in data:
            validate_data(value, depth+1)
    elif isinstance(data, str):
        if len(data) > 160 or not data.isprintable():
            raise ValueError('Invalid live text')
    elif type(data) not in (int, float, bool) or not math.isfinite(data) or abs(data) > 1e15:
        raise ValueError('Invalid live value')


def exchange(server, device, target, record, spec, secret):
    from store import ANDROID_ID
    package = record['android']['packageId']
    if not ANDROID_ID.fullmatch(package) or package.startswith(('android.', 'com.android.', 'com.ultrabar.')):
        raise ValueError('Invalid package')

    def adb(*args, **kwargs):
        return server.adb('-s', target, *args, **kwargs)

    if adb('shell', 'getprop', 'ro.serialno') != device:
        raise ValueError('Device changed')
    apk = adb('shell', 'pm', 'path', package)
    if not re.fullmatch(r'package:/data/app/[a-zA-Z0-9_~./+=-]+/base\.apk', apk):
        raise ValueError('Deploy the bundled app')
    if adb('shell', 'sha256sum', apk[8:]).split()[0] != record['artifact']['sha256']:
        raise ValueError('Deploy the reviewed APK')
    dump = adb('shell', 'dumpsys', 'package', package)
    uid = re.search(r'^\s*userId=(1\d{4})\s*$', dump, re.M)
    if not uid or adb('shell', 'su', uid[1], 'id', '-u') != uid[1]:
        raise ValueError('Ordinary app UID required')
    base = '/data/user/0/' + package + '/files/ultrabar-live'
    prefix = 'su ' + uid[1] + ' sh -c '

    def call(operation, **fields):
        revision = uuid.uuid4().hex
        envelope = dict(api=1, revision=revision, operation=operation, widget=spec['widgetKey'], **fields)
        raw = json.dumps(envelope, allow_nan=False, separators=(',', ':')).encode()
        if len(raw) > 32768:
            raise ValueError('Live settings too large')
        tmp = base + '/' + revision + '.tmp'
        adb('exec-in', prefix + f"'umask 077; mkdir -p {base} && cat > {tmp} && mv {tmp} {base}/request.json'",
            input_data=raw)
        adb('shell', 'am', 'broadcast', '--include-stopped-packages', '-n', package+'/.StudioLiveReceiver',
            '-a', package+'.STUDIO_LIVE', timeout=55)
        raw = adb('exec-out', 'su', uid[1], 'head', '-c', '131073', base+'/response.json', binary=True)
        data = json.loads(raw) if len(raw) <= 131072 else {}
        if data.get('revision') != revision or data.get('api') != 1 or type(data['api']) is not int:
            raise ValueError('Invalid app response')
        return data

    encrypted = seal(call('key')['publicKey'], secret) if secret else ''
    result = call('read', settings=spec.get('packageSettings', {}), sealed=encrypted)
    pages = result['pages']
    if not isinstance(pages, list) or not pages or not all(isinstance(p, dict) for p in pages):
        raise ValueError('Expected live pages')
    validate_data(pages)
    if secret and secret.decode() in json.dumps(pages, ensure_ascii=False):
        raise ValueError('Unsafe live data')
    return pages


class LiveWidgets:
    def __init__(self, server):
        from desktop_live import Desktop
        self.desktop = Desktop(server)
        self.server = server
        self.lock = threading.RLock()
        self.io = threading.Lock()
        self.cache = {}
        self.pending = set()
        self.generation = 0

    def path(self, device, record, widget):
        android = record['android']
        scope = [device, record['id'], android['packageId'], android['signerSha256'], widget]
        name = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
        return self.server.DATA_DIR / 'live-connections' / (name+'.json')

    def configure(self, body):
        device = (self.server.connection.get('snapshot') or {}).get('device_id')
        if not device or body.get('device') != device:
            raise EditError('Connect to the same Core first.')
        match = binding(self.server.store.records(), body)
        if not match or not match[1].get('secretLabel'):
            raise EditError('Choose an installed live app with a connection field.')
        path = self.path(device, match[0], body['widgetKey'])
        with self.lock:
            if body.get('remove') is True:
                path.unlink(missing_ok=True)
            elif 'secret' in body:
                secret = body['secret']
                if not isinstance(secret, str) or not secret.isprintable() or not 1 <= len(secret.encode()) <= 190:
                    raise EditError('Enter a connection secret of 1–190 bytes.')
                atomic_json(path, dict(protected=base64.b64encode(protect(secret.encode())).decode()))
            else:
                return path.exists()
            self.generation += 1
            self.cache.clear()
            return path.exists()

    def sample(self, match, spec, device, target=None, interaction=None):
        record, live = match
        if 'desktop' in live:
            return self.desktop.session(record,live,spec['widgetKey']).sample(spec.get('packageSettings',{}),interaction)
        path = self.path(device, record, spec['widgetKey'])
        key = (path, record['artifact']['sha256'], json.dumps(spec.get('packageSettings', {}), sort_keys=True))
        now = time.monotonic()
        with self.lock:
            if live.get('secretLabel') and not path.exists():
                return dict(status='setup')
            expiry, pages = self.cache.get(key, (0, None))
            if target and now >= expiry and key not in self.pending and len(self.pending) < 16:
                self.pending.add(key)
                threading.Thread(target=self.refresh, args=(self.generation, key, device, target, match, spec.copy()),
                                 daemon=True).start()
            if pages and now < expiry+55:
                return dict(status='ready', data=pages[int(now//live.get('pageSeconds', 10)) % len(pages)])
            return dict(status='loading' if key in self.pending else 'error' if expiry else 'deploy')

    def refresh(self, generation, key, device, target, match, spec):
        record, live = match
        pages = None
        try:
            with self.io:
                if generation != self.generation or self.server.connection.get('target') != target:
                    return
                secret = None
                if live.get('secretLabel'):
                    secret = protect(base64.b64decode(json.loads(key[0].read_text())['protected']), True)
                pages = exchange(self.server, device, target, record, spec, secret)
        except Exception:
            # Untrusted app output, device errors and secrets never enter the log.
            pass
        finally:
            with self.lock:
                self.pending.discard(key)
                if generation == self.generation:
                    if len(self.cache) >= 64:
                        self.cache.pop(next(iter(self.cache)))
                    self.cache[key] = (time.monotonic()+live['interval'], pages)


def register(server):
    bridge = server.live_widgets = LiveWidgets(server)

    @server.app.post('/api/live-widgets/connection')
    def connection():
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            raise EditError('Choose a live app.')
        return jsonify(saved=bridge.configure(body))

    @server.app.post('/api/live-widgets/action')
    def live_action():
        body = request.get_json(silent=True)
        match = binding(server.store.records(),body) if isinstance(body,dict) else None
        if not match or 'desktop' not in match[1]:
            raise EditError('Select an installed desktop widget.')
        try:
            return jsonify(bridge.desktop.session(*match,body['widgetKey']).authorize(body.get('action')))
        except EditError:
            raise
        except Exception:
            raise EditError('Connection failed. Check your network and credential storage.') from None
