"""Store PC-owned gesture sequences locally and put one trigger on Core."""
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import re

from editor import EditError, atomic_json, clean

KEY = re.compile(r'[a-f0-9]{64}')
PACKAGE = re.compile(r'[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+')
UNITS = {'ms': 1, 's': 1000, 'min': 60000}


def scenes(profiles):
    def walk(node):
        if isinstance(node, list):
            for child in node:
                yield from walk(child)
        elif isinstance(node, dict):
            if isinstance(node.get('actions'), list):
                yield node
            else:
                for child in node.values():
                    yield from walk(child)
    for profile in profiles:
        for module in profile.get('module', []):
            yield from walk(module.get('config'))


def first_value(action):
    return next((item.get('value') for item in (action.get('values') or []) if isinstance(item,dict) and item.get('id') == '1'), None)


def control(action):
    if not isinstance(action,dict) or action.get('type') != 'PC_CONTROL':
        return {}
    value = first_value(action)
    payload = value.get('payload') if isinstance(value,dict) else None
    return payload if isinstance(payload,dict) else {}


def duration(action):
    amount, unit = action.get('amount'), action.get('unit')
    if type(amount) not in (int,float) or not isinstance(unit,str) or unit not in UNITS:
        raise EditError('Choose a duration and unit.')
    ms = Decimal(str(amount)) * UNITS[unit]
    if not ms.is_finite() or not 1 <= ms <= 2**53-1 or ms != ms.to_integral_value():
        raise EditError('Choose a positive duration in whole milliseconds.')
    return int(ms)


def steps(actions, saved):
    result = []
    for action in actions:
        if not isinstance(action,dict):
            raise EditError('Invalid sequence step.')
        if action.get('type') == 'STUDIO_DELAY':
            result.append(('delay', duration(action)))
        elif action.get('type') == 'ACTIVITY' and PACKAGE.fullmatch(str(first_value(action))):
            result.append(('core', first_value(action)))
        elif control(action).get('action') == 'studioAction':
            key = control(action).get('params', {}).get('id')
            if not isinstance(key,str) or key not in saved:
                raise EditError('A sequence references a PC action that is no longer saved for this Core.')
            result.append(('pc', saved[key]))
        else:
            raise EditError('This sequence contains a legacy action that Studio cannot run. Use a saved PC action or a Core app with Delay.')
    return result


def identifier(actions):
    return hashlib.sha256(json.dumps(clean(actions), sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def directory(root, device):
    return root / 'sequences' / hashlib.sha256(device.encode()).hexdigest()


def compile_profiles(server, profiles, device):
    wire = deepcopy(profiles)
    for scene in scenes(wire):
        actions = scene['actions']
        managed = scene.pop('_studioSequence', False)
        if not actions or not (managed or any(a.get('type') == 'STUDIO_DELAY' for a in actions)):
            continue
        saved = {a['id']: a for a in server.companion.actions() if a.get('device_id') == device}
        steps(actions, saved)
        key = identifier(actions)
        path = directory(server.DATA_DIR, device) / (key + '.json')
        if not path.exists():
            atomic_json(path, clean(actions))
        scene['actions'] = [dict(type='PC_CONTROL', values=[dict(id='1', value=dict(output=10,
            payload=dict(action='studioSequence', params=dict(id=key))))])]
    return wire


def expand(root, device, profiles):
    for scene in scenes(profiles):
        scene.pop('_studioSequence', None)  # Only a locally stored trigger can restore this flag.
        actions = scene['actions']
        if len(actions) != 1 or control(actions[0]).get('action') != 'studioSequence':
            continue
        key = control(actions[0]).get('params', {}).get('id')
        if not isinstance(key,str) or not KEY.fullmatch(key):
            continue
        try:
            local = json.loads((directory(root,device)/(key+'.json')).read_text(encoding='utf8'))
        except FileNotFoundError:
            continue
        if identifier(local) != key:
            raise EditError('The saved action sequence does not match the deployed trigger.')
        scene.update(actions=local, _studioSequence=True)
    return profiles
