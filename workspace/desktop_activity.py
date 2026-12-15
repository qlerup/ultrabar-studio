"""Opt-in match notifications for an app's deployed desktop rules.

No process list is persisted or provided to a package. A receiver gets just
its own setting key and a boolean. Only a successful deployment enables it.
"""
import json
import logging
import threading
import time

from core_notifications import installed_digest
from program_contract import validate_desktop


def matching_names(wanted):
    import psutil
    try:
        return {name for process in psutil.process_iter(['name'], ad_value=None)
                if (name := (process.info['name'] or '').casefold()) in wanted}
    except psutil.Error as exc:
        raise OSError('Process snapshot unavailable.') from exc


def file_stamp(path):
    try:
        stat = path.stat()
        return stat.st_ino, stat.st_mtime_ns, stat.st_size
    except FileNotFoundError:
        return None


def enabled_rules(server, device):
    from editor import draft_path
    from store import ANDROID_ID
    try:
        receipt = json.loads(draft_path(server, device).with_suffix('.deployed.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        return {}
    if receipt.get('in_progress') or not receipt.get('settings'):
        return {}
    rules = {}
    for record in server.store.records().values():
        watch = record.get('desktop', {}).get('activity')
        if not watch:
            continue
        validate_desktop(record)
        package = record['android']['packageId']
        if not ANDROID_ID.fullmatch(package) or package.startswith(('android.', 'com.android.', 'com.ultrabar.')):
            continue
        deployed = receipt.get('apps', {}).get(package)
        fingerprint = server.store.fingerprint(record)
        if not deployed or deployed[0] != fingerprint or receipt.get('packages', {}).get(record['id']) != fingerprint:
            continue
        enabled = receipt['settings'].get(package, {})
        for key, name in watch['bindings'].items():
            if enabled.get(key) is True:
                identity = device, package, record['artifact']['sha256'], key
                rules[identity] = name.casefold(), watch['intervalSeconds']
    return rules


class ActivityMonitor:
    def __init__(self, server):
        self.server = server
        self.stop = threading.Event()
        self.next_check = {}
        self.active = set()
        self.stamp = None
        self.rules = {}

    def start(self):
        threading.Thread(target=self.run, name='StudioPackageActivity', daemon=True).start()

    def run(self):
        while not self.stop.wait(1):
            try:
                # The editor owns the device during Deploy. Do not slow or race it.
                if self.server.device_lock.acquire(blocking=False):
                    try:
                        self.poll(time.monotonic())
                    finally:
                        self.server.device_lock.release()
            except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, self.server.DeviceError) as exc:
                logging.debug('Desktop activity temporarily unavailable (%s)', type(exc).__name__)

    def deployed_rules(self, device):
        # Both inputs are atomically replaced. Avoid parsing the whole library
        # on idle ticks, but stop matching as soon as either input changes.
        from editor import draft_path
        if not device:
            self.rules, self.stamp = {}, None
        else:
            stamp = (device, file_stamp(draft_path(self.server, device).with_suffix('.deployed.json')),
                     file_stamp(self.server.DATA_DIR / 'store' / 'installed.json'))
            if stamp != self.stamp:
                self.rules = enabled_rules(self.server, device)
                self.stamp = stamp
        return self.rules

    def poll(self, now):
        server = self.server
        target = server.connection.get('target')
        device = (server.connection.get('snapshot') or {}).get('device_id')
        rules = self.deployed_rules(device if target else None)
        self.active.intersection_update(rules)
        self.next_check = {key: when for key, when in self.next_check.items() if key in rules}
        due = [key for key in rules if now >= self.next_check.get(key, 0)]
        if not due:
            return
        names = matching_names({rules[key][0] for key in due})
        verified = set()
        for identity in due:
            _, package, digest, key = identity
            name, interval = rules[identity]
            self.next_check[identity] = now + interval
            running = name in names
            if not running and identity not in self.active:
                continue
            if not verified and server.connected_serial(target) != device:
                return
            if (package, digest) not in verified:
                if installed_digest(server, target, package) != digest:
                    continue
                verified.add((package, digest))
            reply = server.adb('-s', target, 'shell', 'am', 'broadcast', '--include-stopped-packages',
                               '-n', package + '/.StudioActivityReceiver', '-a', package + '.STUDIO_ACTIVITY',
                               '--es', 'setting', key, '--ez', 'active', 'true' if running else 'false',
                               timeout=5)
            if 'Broadcast completed:' in reply:
                if running:
                    self.active.add(identity)
                else:
                    self.active.discard(identity)
