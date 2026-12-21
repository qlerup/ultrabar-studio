"""UltraBar Studio: local, read-only starting point for our own workspace."""
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
import re
import sys
from pathlib import Path
import secrets
import subprocess
import threading
import xml.etree.ElementTree as ET

from flask import Flask, jsonify, request, send_file
import updates
import startup
import webbrowser
from hardware import MODULE_SERIAL, ModuleDiscovery, inventory, register_can_modules

ROOT = Path(__file__).resolve().parent
PACKAGED = getattr(sys, 'frozen', False)
ADB = ROOT / 'platform-tools' / 'adb.exe' if PACKAGED else ROOT.parent / 'tools' / 'platform-tools' / 'adb.exe'
AAPT = ROOT / 'assets/android/aapt.exe' if os.name == 'nt' else Path('/usr/bin/aapt')
DATA_DIR = Path(os.environ.get('LOCALAPPDATA', str(Path.home()))) / 'UltraBar Studio' if PACKAGED else ROOT / 'data'
if sys.platform == 'linux':
    ADB = Path('/usr/bin/adb')
    DATA_DIR = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'ultrabar-studio'
PREFERENCES = '/data/user/0/com.ultrabar.launch/shared_prefs/my_preferences.xml'
app = Flask(__name__, static_folder='static', static_url_path='/static')
app.config['MAX_CONTENT_LENGTH'] = 3*1024*1024
app.config['ALLOWED_HOSTS'] = {'127.0.0.1:8741', 'localhost:8741'}
SESSION_TOKEN = secrets.token_urlsafe(32)
device_lock = threading.Lock()
transport_lock = threading.Lock()
connection = {'target': None, 'snapshot': None}
discovery_lock = threading.Lock()
pairing_lock = threading.Lock()
module_discovery = ModuleDiscovery()


class DeviceError(Exception):
    pass


def adb(*args, binary=False, input_data=None, timeout=15):
    try:
        result = subprocess.run([str(ADB), *args], capture_output=True, timeout=timeout, input=input_data,
                                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except subprocess.TimeoutExpired as exc:
        raise DeviceError('The device is not responding. Check WiFi ADB and the IP address.') from exc
    except OSError as exc:
        raise DeviceError('ADB could not start. Check the application installation.') from exc
    if result.returncode:
        # Do not leak device file contents or command output into errors.
        raise DeviceError('Could not read the device. Check the connection and WiFi ADB.')
    return result.stdout if binary else result.stdout.decode('utf-8', errors='replace').strip()


def connect_transport(target):
    with transport_lock:
        # adb connect can retain a stale offline TCP transport after sleep.
        rows = [line.split() for line in adb('devices').splitlines()]
        if [target, 'offline'] in rows:
            adb('disconnect', target)
        result = adb('connect', target)
        if not result.lower().startswith(('connected to ', 'already connected to ')):
            raise DeviceError('Could not connect. Check the Core IP address and WiFi ADB.')


def connected_serial(target):
    args = ('-s', target, 'shell', 'getprop', 'ro.serialno')
    try:
        return adb(*args) or target
    except DeviceError:
        connect_transport(target)
        return adb(*args) or target


def validate_target(value):
    if not isinstance(value, str):
        raise ValueError('Enter an IPv4 address and optional port, e.g. 10.10.0.181:5555.')
    host, separator, port = value.strip().partition(':')
    address = ipaddress.IPv4Address(host)
    port = int(port) if separator else 5555
    if not address.is_private or address.is_loopback or address.is_unspecified or address.is_multicast:
        raise ValueError('Use a local network address for your UltraBar X.')
    if not 1 <= port <= 65535:
        raise ValueError('The port must be between 1 and 65535.')
    return f'{address}:{port}'


def parse_profiles(raw):
    try:
        root = ET.fromstring(raw)
        entry = root.find("./string[@name='app_data']")
        data = json.loads(entry.text) if entry is not None else None
        if not isinstance(data, dict) or not isinstance(data.get('profiles'), list):
            raise ValueError()
        for profile in data['profiles']:
            if not isinstance(profile, dict) or not isinstance(profile.get('module', []), list):
                raise ValueError()
        return data
    except (ET.ParseError, ValueError, TypeError) as exc:
        raise DeviceError('Could not read the profile format. No settings have been changed.') from exc


def save_profile_backup(raw):
    # Content-addressed backups: repeated refreshes do not create duplicate files.
    digest = hashlib.sha256(raw).hexdigest()
    directory = DATA_DIR / 'backups'
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f'{digest}.xml'
    if not path.exists():
        temp = path.with_suffix('.tmp')
        temp.write_bytes(raw)
        temp.replace(path)
    return digest, path.name


def read_snapshot(target):
    model = adb('-s', target, 'shell', 'getprop', 'ro.product.model')
    if model != 'CB01':
        raise DeviceError('The connected device is not the expected CoreBAR (CB01).')
    device_id = adb('-s', target, 'shell', 'getprop', 'ro.serialno') or target
    raw = adb('-s', target, 'exec-out', 'cat', PREFERENCES, binary=True)
    data = parse_profiles(raw)
    from sequences import expand
    expand(DATA_DIR, device_id, data["profiles"])
    digest, backup = save_profile_backup(raw)
    snapshot = {'target': target, 'model': model, 'read_at': datetime.now(timezone.utc).isoformat(),
                'sha256': digest, 'backup': backup, 'profiles': data['profiles'], 'device_id': device_id,
                'layout_order': read_layouts().get(device_id, [])}
    snapshot['hardware'] = inventory(data, target, adb, ROOT, discovered=module_discovery.recent((device_id, target)))
    from previews import revision
    snapshot['preview_revision'] = revision(data, target, adb)
    return snapshot


def read_layouts():
    try:
        data = json.loads((DATA_DIR / 'layouts.json').read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError()
        return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise DeviceError('Could not read saved layouts. Your existing file has been preserved.') from exc


@app.post('/api/layout')
def save_layout():
    data = request.get_json(silent=True)
    order = data.get('order') if isinstance(data, dict) else None
    if (not isinstance(order, list) or not 1 <= len(order) <= 128
            or any(not isinstance(key, str) or not re.fullmatch(r'core|[0-9A-Fa-f]{16}', key) for key in order)
            or len(set(order)) != len(order) or order.count('core') != 1):
        return jsonify(error='Invalid layout order.'), 400
    with device_lock:
        current = connection['snapshot']
        if not current or data.get('device_id') != current.get('device_id'):
            return jsonify(error='The connected device changed. Reconnect before saving the layout.'), 409
        layouts = read_layouts()
        layouts[current['device_id']] = order
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        path = DATA_DIR / 'layouts.json'
        try:
            path.with_suffix('.tmp').write_text(json.dumps(layouts, indent=2), encoding='utf-8')
            path.with_suffix('.tmp').replace(path)
        except OSError as exc:
            raise DeviceError('Could not save the layout. Please try again.') from exc
        current['layout_order'] = order
    return jsonify(order=order)


@app.before_request
def protect_local_api():
    if request.host not in app.config['ALLOWED_HOSTS']:
        return jsonify(error='Unknown host.'), 403
    if request.path.startswith('/api/') and not secrets.compare_digest(
            request.headers.get('X-Studio-Token', ''), SESSION_TOKEN):
        return jsonify(error='Reload the app to connect.'), 403


@app.after_request
def response_headers(response):
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'self'; img-src 'self' blob: https://sslcdn.lifex360.com/icon/; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'"
    return response


@app.errorhandler(DeviceError)
def device_error(error):
    return jsonify(error=str(error)), 502


@app.get('/')
def index():
    html = (ROOT / 'static' / 'index.html').read_text(encoding='utf-8')
    return html.replace('__SESSION_TOKEN__', SESSION_TOKEN).replace('__APP_VERSION__', updates.VERSION)


release_checker = updates.ReleaseChecker()

@app.get('/api/updates')
@app.post('/api/updates')
def check_updates():
    try:
        return jsonify(release_checker.check(force=request.method=='POST'))
    except updates.UpdateError as exc:
        return jsonify(error=str(exc)), 502


updater = updates.Updater(release_checker.check)

@app.get('/api/updates/status')
def update_status():
    return jsonify(updater.status())

@app.post('/api/updates/download')
def download_update():
    try:return jsonify(updater.start(DATA_DIR / 'updates')),202
    except updates.UpdateError as exc:return jsonify(error=str(exc)),409

@app.post('/api/updates/install')
def install_update():
    try:
        if store.status() and store.status().get('state')=='running':
            return jsonify(error='Wait for the current store installation to finish.'),409
        return jsonify(updater.launch(getattr(sys.modules[__name__], 'update_launcher', None)))
    except updates.UpdateError as exc:return jsonify(error=str(exc)),409


@app.post('/api/updates/open')
def open_updates():
    # Open only the fixed release page in the system browser, outside the app.
    if not webbrowser.open(updates.RELEASES_URL + '/latest'):
        return jsonify(error='Could not open your browser. Visit ' + updates.RELEASES_URL), 502
    return jsonify(ok=True)


@app.get('/api/preferences')
def preferences():
    try:
        data = json.loads((DATA_DIR / 'preferences.json').read_text())
        return jsonify(target=validate_target(data.get('target')), setup_seen=(DATA_DIR / 'setup-seen').exists())
    except (OSError, ValueError, TypeError, AttributeError):
        return jsonify(target='', setup_seen=(DATA_DIR / 'setup-seen').exists())


@app.get('/api/settings')
def get_settings():
    try:
        return jsonify(start_with_windows=startup.enabled(), startup_supported=startup.supported())
    except OSError as exc:
        raise DeviceError('Could not read Windows startup settings. Please try again.') from exc


@app.post('/api/settings')
def save_settings():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or set(data) != {'start_with_windows'} or type(data['start_with_windows']) is not bool:
        return jsonify(error='Choose whether Studio should start with Windows.'), 400
    if not startup.supported():
        return jsonify(error='Install the Windows app to enable startup with Windows.'), 409
    try:
        startup.set_enabled(data['start_with_windows'])
        return jsonify(start_with_windows=startup.enabled(), startup_supported=True)
    except OSError as exc:
        raise DeviceError('Could not save Windows startup settings. Please try again.') from exc


@app.post('/api/setup-seen')
def setup_seen():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    (DATA_DIR / 'setup-seen').touch()
    return jsonify(ok=True)


@app.get('/api/discover')
def discover_devices():
    from discovery import discover
    if not discovery_lock.acquire(blocking=False):
        return jsonify(error='A device search is already running.'), 409
    try:
        return jsonify(devices=discover())
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise DeviceError('Device search could not complete. You can still enter the IP address manually.') from exc
    finally:
        discovery_lock.release()


@app.post('/api/connect')
def connect():
    body = request.get_json(silent=True)
    try:
        target = validate_target(body.get('target') if isinstance(body, dict) else None)
    except ValueError:
        return jsonify(error='Enter a valid local IPv4 address and port.'), 400
    with device_lock:
        connect_transport(target)
        snapshot = read_snapshot(target)
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        settings_file = DATA_DIR / 'preferences.json'
        settings_file.with_suffix('.tmp').write_text(json.dumps({'target': target}))
        settings_file.with_suffix('.tmp').replace(settings_file)
        connection.update(target=target, snapshot=snapshot)
    return jsonify(snapshot)


@app.post('/api/refresh')
def refresh():
    with device_lock:
        if not connection['target']:
            return jsonify(error='Connect to a device first.'), 409
        snapshot = read_snapshot(connection['target'])
        connection['snapshot'] = snapshot
    return jsonify(snapshot)


@app.post('/api/core/pair')
def pair_core():
    from bridge import BridgeRejected, pair

    body = request.get_json(silent=True)
    target = body.get('target') if isinstance(body, dict) else None
    with device_lock:
        if not target or target != connection['target']:
            return jsonify(error='Connect to this CoreBAR before requesting approval.'), 409
    if not pairing_lock.acquire(blocking=False):
        return jsonify(error='CoreBAR approval is already in progress.'), 409
    try:
        pair(target, adb, ROOT)
    except (BridgeRejected, TimeoutError):
        return jsonify(error='Approval did not complete. Try again and confirm on the CoreBAR screen.'), 409
    except (OSError, ValueError):
        return jsonify(error='Could not start CoreBAR approval. Check that CoreBAR is awake and connected.'), 502
    finally:
        pairing_lock.release()
    return jsonify(ok=True)


@app.get('/api/screen')
def screen():
    with device_lock:
        if not connection['target']:
            return jsonify(error='Connect to a device first.'), 409
        data = adb('-s', connection['target'], 'exec-out', 'screencap', '-p', binary=True)
        try:
            power = adb('-s', connection['target'], 'shell', 'dumpsys', 'power')
            match = re.search(r'Display Power: state=(\w+)', power)
            screen_state = match.group(1) if match else 'UNKNOWN'
        except DeviceError:
            screen_state = 'UNKNOWN'
    if not data.startswith(b'\x89PNG\r\n\x1a\n'):
        raise DeviceError('Could not capture the screen.')
    response = app.response_class(data, mimetype='image/png')
    response.headers['X-Core-Screen-State'] = screen_state
    return response


@app.get('/api/hardware')
def hardware_status():
    with device_lock:
        target = connection['target']
        if not target:
            return jsonify(error='Connect to a device first.'), 409
        if connected_serial(target) != connection['snapshot']['device_id']:
            raise DeviceError('A different Core is at this address. Select it under Manage connection.')
        # Refresh metadata as well, so newly attached modules acquire their type.
        # No profile backup or profile reload is needed for status polling.
        raw = adb('-s', target, 'exec-out', 'cat', PREFERENCES, binary=True)
        data = parse_profiles(raw)
        device = (connection['snapshot']['device_id'], target)
        result = inventory(data, target, adb, ROOT, discovered=module_discovery.recent(device))
        result['discovering'] = module_discovery.active(device)
        from previews import revision
        preview_revision = revision(data, target, adb)
        connection['snapshot']['hardware'] = result
    return jsonify(target=target, hardware=result, preview_revision=preview_revision)


@app.post('/api/modules/scan')
def search_modules():
    from bridge import PairingRequired, read_token

    with device_lock:
        target, current = connection['target'], connection['snapshot']
        if not target or not current:
            return jsonify(error='Connect to CoreBAR first.'), 409
        try:
            read_token(target, adb)
        except PairingRequired:
            return jsonify(error='Request CoreBAR approval under Manage connection before searching.'), 409
        module_discovery.start((current['device_id'], target), target, adb, ROOT)
    return jsonify(ok=True)


@app.post('/api/modules/register')
def add_modules():
    from bridge import BridgeRejected, PairingRequired, request as bridge_request
    from editor import clean

    body = request.get_json(silent=True)
    serials = body.get('serials') if isinstance(body, dict) else None
    if (not isinstance(serials, list) or not 1 <= len(serials) <= 32
            or any(not isinstance(serial, str) or not MODULE_SERIAL.fullmatch(serial) for serial in serials)
            or len(set(serials)) != len(serials)):
        return jsonify(error='Select valid modules from the search results.'), 400
    with device_lock:
        target, current = connection['target'], connection['snapshot']
        if (not target or not current or body.get('device_id') != current['device_id']
                or (adb('-s', target, 'shell', 'getprop', 'ro.serialno') or target) != current['device_id']):
            return jsonify(error='The connected CoreBAR changed. Search for modules again.'), 409
        device = (current['device_id'], target)
        raw = adb('-s', target, 'exec-out', 'cat', PREFERENCES, binary=True)
        data = parse_profiles(raw)
        original = clean(data.get('configuration') or {})
        try:
            updated = register_can_modules(original, module_discovery.recent(device), serials)
        except ValueError as exc:
            return jsonify(error=str(exc)), 409
        if updated != original:
            save_profile_backup(raw)
            try:
                bridge_request(target, adb, ROOT, 30300, updated)
            except PairingRequired:
                return jsonify(error='Request CoreBAR approval under Manage connection before adding modules.'), 409
            except BridgeRejected:
                return jsonify(error='CoreBAR rejected the module registration.'), 502
            except (OSError, EOFError):
                pass  # A transport interruption may occur after the configuration was saved.
            data = parse_profiles(adb('-s', target, 'exec-out', 'cat', PREFERENCES, binary=True))
            if clean(data.get('configuration') or {}) != updated:
                return jsonify(error='Could not verify the module registration. Reload the search before retrying.'), 502
        result = inventory(data, target, adb, ROOT, discovered=module_discovery.recent(device))
        result['discovering'] = module_discovery.active(device)
        current['hardware'] = result
    return jsonify(hardware=result)


firmware_lock = threading.Lock()
firmware_progress = {}


@app.get('/api/modules/info')
def module_info():
    from bridge import BridgeRejected, PairingRequired, Stream
    from module_firmware import live_property

    serial = request.args.get('serial', '')
    with device_lock:
        current, target = connection['snapshot'], connection['target']
        if not current or not target or request.args.get('device_id') != current['device_id']:
            return jsonify(error='Select the module on the connected CoreBAR again.'), 409
        device = next((d for d in current.get('hardware', {}).get('devices', [])
                       if d['serial'] == serial), None)
        if not device:
            return jsonify(error='Module is no longer registered.'), 404
        try:
            if connected_serial(target) != current['device_id']:
                return jsonify(error='The connected CoreBAR changed.'), 409
            with Stream(target, adb, ROOT) as stream:
                states = stream.query(30730, [], timeout=6)
                online = any(s.get('serialNo') == serial and s.get('online') is True for s in states)
                result = dict(online=online, firmware=None, product_id=None)
                if online:
                    for field, prop in [('firmware', 5), ('product_id', 0)]:
                        try:
                            result[field] = live_property(stream, serial, prop)
                        except (BridgeRejected, TimeoutError):
                            continue
                return jsonify(result)
        except (PairingRequired, OSError, EOFError, ValueError, DeviceError):
            return jsonify(error='Could not read live module information from CoreBAR.'), 502


@app.get('/api/modules/firmware/progress')
def module_flash_progress():
    return jsonify(firmware_progress)


@app.post('/api/modules/firmware/<operation>')
def module_firmware(operation):
    from bridge import BridgeRejected, PairingRequired, Stream
    from hardware import registered_endpoints
    from module_firmware import MAX_FILE, PACK_SIZE, check_live_product, inspect_image, transfer
    global firmware_progress

    if operation not in ('inspect', 'flash'):
        return jsonify(error='Unknown operation.'), 404
    if not request.content_length or request.content_length > MAX_FILE + 16384:
        return jsonify(error='Choose a module OTA file up to 1 MiB.'), 413
    upload = request.files.get('firmware')
    serial = request.form.get('serial', '')
    if upload is None or not MODULE_SERIAL.fullmatch(serial.upper()):
        return jsonify(error='Select a module and firmware file.'), 400
    image = upload.read(MAX_FILE + 1)
    if not firmware_lock.acquire(blocking=False):
        return jsonify(error='Another firmware operation is active.'), 409
    try:
        with device_lock:
            target, current = connection['target'], connection['snapshot']
            if (not target or not current or request.form.get('device_id') != current['device_id']
                    or connected_serial(target) != current['device_id']):
                return jsonify(error='The connected CoreBAR changed. Select the module again.'), 409
            data = parse_profiles(adb('-s', target, 'exec-out', 'cat', PREFERENCES, binary=True))
            matches = [item for item in registered_endpoints(data.get('configuration') or {})
                       if item.get('serialNumber') == serial]
            if len(matches) != 1 or matches[0].get('interfaceType') not in PACK_SIZE:
                return jsonify(error='The selected module is unavailable.'), 409
            module = matches[0]
            info = inspect_image(image, module.get('productId'))
            if operation == 'inspect':
                return jsonify(info)
            with Stream(target, adb, ROOT) as stream:
                states = stream.query(30730, [], timeout=6)
                if not any(item.get('serialNo') == serial and item.get('online') is True for item in states):
                    return jsonify(error='The selected module is offline.'), 409
                def progress(sent, total):
                    global firmware_progress
                    firmware_progress = dict(serial=serial, sent=sent, total=total)
                try:
                    check_live_product(stream, serial, image)
                except (BridgeRejected, OSError, EOFError):
                    return jsonify(error='Could not verify the live product ID. Flash blocked.'), 409
                progress(0, info['size'])
                transfer(stream, serial, module['interfaceType'], image[64:], progress)
        return jsonify(ok=True)
    except PairingRequired:
        return jsonify(error='Approve Studio on CoreBAR before updating firmware.'), 409
    except (ValueError, BridgeRejected) as exc:
        return jsonify(error=str(exc)), 400
    except (OSError, EOFError, DeviceError):
        return jsonify(error='CoreBAR connection interrupted. Check module status before retrying.'), 502
    finally:
        firmware_progress = {}
        firmware_lock.release()


@app.get('/api/cube-previews')
def saved_cube_previews():
    from previews import cube_previews
    with device_lock:
        current = connection['snapshot']
        if not current:
            return jsonify(error='Connect to a device first.'), 409
        result = cube_previews(current['hardware']['devices'], connection['target'], adb)
    return jsonify(previews=result)


@app.get('/api/backup')
def backup():
    with device_lock:
        snapshot = connection['snapshot']
        if snapshot is None:
            return jsonify(error='Load a profile first.'), 409
        path = DATA_DIR / 'backups' / snapshot['backup']
    return send_file(path, as_attachment=True, download_name='ultrabar-profil-backup.xml')


import local_audio
local_audio.register(sys.modules[__name__])
from editor import register_editor
register_editor(sys.modules[__name__])
from pc import register_pc
register_pc(sys.modules[__name__])
from native_widgets import NativeWidgets
native_widgets = NativeWidgets(sys.modules[__name__])

from desktop_activity import ActivityMonitor
activity_monitor = ActivityMonitor(sys.modules[__name__])

from pc_standby import Standby
pc_standby = Standby(sys.modules[__name__])

from store import register_store
register_store(sys.modules[__name__])
import app_settings
app_settings.register(sys.modules[__name__])
import bambu
bambu.register(sys.modules[__name__])
import live_widgets
live_widgets.register(sys.modules[__name__])
import ha_bridge
ha_bridge.register(sys.modules[__name__])
import studio_integrations
studio_integrations.register(sys.modules[__name__])

if __name__ == '__main__':
    from waitress import serve
    print('UltraBar Studio: http://127.0.0.1:8741', flush=True)
    pc_standby.start()
    activity_monitor.start()
    try:
        serve(app, host='127.0.0.1', port=8741, threads=4)
    finally:
        pc_standby.close()
        activity_monitor.stop.set()
