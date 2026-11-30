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


MEDIA_KEYS = {
    'STUDIO_VOLUME': {'up': (0xAF, 'KEYCODE_VOLUME_UP'), 'down': (0xAE, 'KEYCODE_VOLUME_DOWN')},
    'STUDIO_MUTE': {'toggle': (0xAD, 'KEYCODE_VOLUME_MUTE')},
    'STUDIO_MUSIC': {'stop': (0xB2, 'KEYCODE_MEDIA_STOP'), 'playPause': (0xB3, 'KEYCODE_MEDIA_PLAY_PAUSE'),
                     'next': (0xB0, 'KEYCODE_MEDIA_NEXT'), 'previous': (0xB1, 'KEYCODE_MEDIA_PREVIOUS')},
}
LOCAL_TYPES = ('STUDIO_WEBSITE', *MEDIA_KEYS)


def local_step(action):
    if action['type'] == 'STUDIO_WEBSITE':
        from pc import validate_action
        website = validate_action(dict(kind='url', name=action.get('name'), target=action.get('target')))
        return ('pc', website)
    destination, operation = action.get('destination'), action.get('operation')
    if destination not in ('pc', 'core') or not isinstance(operation, str) or operation not in MEDIA_KEYS[action['type']]:
        raise EditError('Choose a supported destination and control.')
    return ('media', (destination, MEDIA_KEYS[action['type']][operation]))


def steps(actions, saved):
    result = []
    for action in actions:
        if not isinstance(action,dict):
            raise EditError('Invalid sequence step.')
        if action.get('type') in LOCAL_TYPES:
            result.append(local_step(action))
        elif action.get('type') == 'STUDIO_PLACE_WINDOW':
            from window_placement import validate
            if not result or result[-1][0] != 'pc':
                raise EditError('Place window must immediately follow Open website or Open PC program.')
            source = result[-1][1]
            if action.get('source') != {k:source[k] for k in ('kind','target')}:
                raise EditError('The linked target changed. Open it again and save its position.')
            result[-1] = ('placed_pc', (source, validate(action.get('layout'))))
        elif action.get('type') == 'STUDIO_DELAY':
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


def trigger(root, device, actions):
    key = identifier(actions)
    path = directory(root, device) / (key + '.json')
    if not path.exists():
        atomic_json(path, clean(actions))
    return dict(type='PC_CONTROL', values=[dict(id='1', value=dict(output=10,
        payload=dict(action='studioSequence', params=dict(id=key))))])


def compile_profiles(server, profiles, device):
    wire = deepcopy(profiles)
    for scene in scenes(wire):
        actions = scene['actions']
        managed = scene.pop('_studioSequence', False)
        if actions and (managed or any(a.get('type') in ('STUDIO_DELAY','STUDIO_PLACE_WINDOW') for a in actions)):
            saved = {a['id']: a for a in server.companion.actions() if a.get('device_id') == device}
            steps(actions, saved)
            scene['actions'] = [trigger(server.DATA_DIR, device, actions)]
        else:
            # Core runs legacy controls itself. Replace just the Studio-owned steps.
            for i, action in enumerate(actions):
                if action.get('type') in LOCAL_TYPES:
                    local_step(action)
                    actions[i] = trigger(server.DATA_DIR, device, [action])
    return wire


def read_trigger(root, device, key):
    if not isinstance(key,str) or not KEY.fullmatch(key):
        return None
    try:
        local = json.loads((directory(root,device)/(key+'.json')).read_text(encoding='utf8'))
    except FileNotFoundError:
        return None
    if identifier(local) != key:
        raise EditError('The saved action sequence does not match the deployed trigger.')
    return local


def expand(root, device, profiles):
    for scene in scenes(profiles):
        scene.pop('_studioSequence', None)
        actions = scene['actions']
        for i, action in enumerate(actions):
            payload = control(action)
            if payload.get('action') != 'studioSequence':
                continue
            local = read_trigger(root, device, payload.get('params', {}).get('id'))
            if local and len(actions) == 1:
                scene.update(actions=local, _studioSequence=True)
            elif local and len(local) == 1 and local[0].get('type') in LOCAL_TYPES:
                actions[i] = local[0]
    return profiles
