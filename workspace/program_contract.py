"""Package programs, API 1. Shared verbatim with Store. Never execute package code."""
import json
import re
import zipfile

MIN_STUDIO = (0, 52, 95)
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_]{0,63}')
PATH = re.compile(r'@(settings|card|metrics|printer|entity|live|page|values)(?:\.[A-Za-z0-9_]{1,64}){0,6}')
OPS = {
    'if': (3, 3), 'eq': (2, 2), 'not': (1, 1), 'any': (1, 12), 'all': (1, 12),
    'first': (2, 12), 'concat': (1, 16), 'match': (4, 32), 'has': (2, 2),
    'round': (1, 2), 'fixed': (2, 2), 'sub': (2, 2), 'mul': (2, 2),
    'div': (2, 2), 'mod': (2, 2), 'floor': (1, 1), 'clamp': (3, 3),
    'number': (1, 1), 'rgb': (1, 1), 'flags': (1, 1),
}


def require(test, message):
    if not test:
        raise ValueError('Package program: ' + message)


def keys(obj, required, optional=()):
    require(isinstance(obj, dict) and set(required) <= obj.keys() <= set(required) | set(optional),
            'missing or unknown property. Expected ' + ', '.join(sorted(set(required) | set(optional))) + '.')


def integer(n, low, high):
    require(type(n) is int and low <= n <= high, f'expected an integer between {low} and {high}.')


def label(s, limit=100):
    require(isinstance(s, str) and 1 <= len(s.strip()) <= len(s) <= limit and s.isprintable(),
            'expected a short plain-text label.')


def mappings(items, roots):
    require(isinstance(items, list) and 1 <= len(items) <= 64, 'declare 1-64 value bindings.')
    names = set()
    budget = 512

    def expression(value, depth):
        nonlocal budget
        budget -= 1
        require(budget >= 0 and depth <= 12, 'calculation is too complex.')
        if isinstance(value, list):
            require(value and isinstance(value[0], str) and value[0] in OPS, 'unsupported operation.')
            low, high = OPS[value[0]]
            require(low <= len(value)-1 <= high, 'wrong number of arguments for ' + value[0] + '.')
            if value[0] == 'match':
                require(len(value) % 2 == 1, 'match needs a key, pairs and a fallback.')
            for arg in value[1:]:
                expression(arg, depth + 1)
        elif isinstance(value, str):
            require(len(value) <= 160 and value.isprintable(), 'invalid text literal.')
            if value.startswith('@'):
                path = PATH.fullmatch(value)
                require(path and path[1] in roots, 'unsupported data source.')
                if path[1] == 'values':
                    require(value.split('.')[1:2] and value.split('.')[1] in names,
                            'use an earlier binding. Forward references and cycles are not allowed.')
        else:
            require(value is None or type(value) is bool or
                    type(value) in (float, int) and abs(value) <= 1e12, 'invalid literal.')

    for item in items:
        require(isinstance(item, list) and len(item) == 2 and isinstance(item[0], str)
                and NAME.fullmatch(item[0]) and item[0] not in names
                and item[0] not in ('constructor', 'prototype', '__proto__'), 'invalid or duplicate value binding.')
        expression(item[1], 0)
        names.add(item[0])


def choice(value, fields):
    require(isinstance(value, str), 'supply a literal or $choice field.')
    if value.startswith('$'):
        field = fields.get(value[1:], {})
        require(field.get('type') == 'choice', 'expected a declared choice field.')
        return {item['value'] for item in field['options']}
    return {value}


def seconds(value, fields):
    if isinstance(value, str) and value.startswith('$'):
        field = fields.get(value[1:], {})
        require(field.get('type') == 'integer', 'expected an integer duration field.')
        integer(field['min'], 2, 3600)
        integer(field['max'], 2, 3600)
        return field['min']
    integer(value, 2, 3600)
    return value


def track(frames, incoming):
    require(isinstance(frames, list) and 2 <= len(frames) <= 12, 'use 2-12 keyframes per track.')
    previous = -1
    for frame in frames:
        require(isinstance(frame, list) and len(frame) == 5
                and all(type(n) in (int, float) for n in frame), 'use [time, opacity, scale, x, y].')
        t, alpha, scale, x, y = frame
        require(previous < t <= 1 and 0 <= alpha <= 1 and .25 <= scale <= 4 and
                -1 <= x <= 1 and -1 <= y <= 1, 'invalid keyframe range or order.')
        previous = t
    require(frames[0][0] == 0 and frames[-1][0] == 1 and
            frames[-1 if incoming else 0][1:] == [1, 1, 0, 0], 'tracks must start and finish at the displayed image.')


def sequence(config, fields):
    keys(config, ('intervalSeconds', 'effect', 'effects'))
    minimum = seconds(config['intervalSeconds'], fields)
    effects = config['effects']
    require(isinstance(effects, dict) and 1 <= len(effects) <= 12 and
            choice(config['effect'], fields) == set(effects), 'supply exactly the selectable effects.')
    for name, effect in effects.items():
        require(NAME.fullmatch(name) and name not in ('constructor', 'prototype'), 'invalid effect name.')
        if effect is None:
            continue
        keys(effect, ('durationMs', 'easing', 'incoming'), ('outgoing',))
        integer(effect['durationMs'], 80, min(3000, minimum * 1000 - 250))
        require(effect['easing'] in ('linear', 'smooth'), 'unknown easing.')
        track(effect['incoming'], True)
        if 'outgoing' in effect:
            track(effect['outgoing'], False)


def validate(panel, kind):
    program = panel['program']
    require(panel.get('api') == 2, 'requires panel API 2.')
    keys(program, ('api', 'pc'), ('core',))
    integer(program['api'], 1, 1)
    pc, core = program['pc'], program.get('core', {})
    keys(pc, (), ('values', 'album', 'drives', 'entityPicker', 'audio'))
    keys(core, (), ('sequence', 'feedback'))
    require(pc, 'supply PC instructions.')
    fields = {f['key']: f for f in panel.get('settings', {}).get('fields', [])}
    roots = {'settings', 'card', 'values'}
    if kind in ('cpu', 'gpu', 'memory', 'disk', 'scene'):
        roots.add('metrics')
    if kind == 'bambu':
        roots.add('printer')
    if kind == 'homeassistant':
        roots.add('entity')
    if 'live' in panel:
        roots.add('live')
    if 'audio' in pc:
        audio = pc['audio']
        require(kind == 'scene' and 'expanded' in panel.get('layout', {}) and 'live' not in panel,
                'audio requires an expanded scene.')
        keys(audio, ('clips','stop','slots','microphone','output','monitor','voiceGain','clipGain'), ('setup','library'))
        if 'setup' in audio:
            setup = audio['setup']
            messages = ('missing','retry','starting','opened','ready','linux')
            keys(setup, ('provider','trigger',*messages))
            require(setup['provider'] == 'vb-cable-46' and setup['trigger'] in ('firstOpen','manual'),
                    'unsupported audio dependency or trigger.')
            for key in messages:
                label(setup[key], 240)
        integer(audio['slots'], 2, 5)
        clips = audio['clips']
        require(isinstance(clips, dict) and 1 <= len(clips) <= 16, 'declare 1-16 clips.')
        boxes = [*clips.values(), audio['stop']]
        if 'library' in audio:
            nav = audio['library']
            keys(nav, ('previous','next','home'), ('swipe','progress'))
            if 'progress' in nav:
                style = nav['progress']
                keys(style, ('color','opacity','radius'))
                require(isinstance(style['color'], str) and re.fullmatch(r'#[0-9a-fA-F]{6}', style['color']),
                        'progress.color must be #RRGGBB.')
                integer(style['opacity'], 1, 60)
                integer(style['radius'], 0, 100)
            require(type(nav.get('swipe', False)) is bool, 'library.swipe must be a boolean.')
            boxes.extend(nav[k] for k in ('previous','next','home'))
        for box in boxes:
            require(isinstance(box,list) and len(box)==4, 'expected a tap rectangle.')
            for i, v in enumerate(box):
                integer(v, 0 if i < 2 else 1, 1000)
            require(box[0]+box[2]<=1000 and box[1]+box[3]<=1000, 'tap outside panel.')
        roles = [audio[k] for k in ('microphone','output','monitor','voiceGain','clipGain')]
        names = list(clips) + roles
        require(all(isinstance(k,str) and k in fields and NAME.fullmatch(k) for k in names)
                and len(set(names)) == len(names), 'use distinct audio fields.')
        for k in names[:-2]:
            f = fields[k]
            require(f['type']=='string' and f['default']=='' and f['maxLength']>=128,
                    'audio selections must start empty.')
        for k in roles[-2:]:
            f = fields[k]
            require(f['type']=='integer' and 0<=f['min']<=f['max']<=100, 'use percentage gains.')
    if 'drives' in pc:
        require(kind == 'disk' and panel.get('sources', {}).get('drive') == 'pc.drives',
                'drive paging requires the drive source.')
        drives = pc['drives']
        keys(drives, ('intervalSeconds', 'large', 'small', 'allLabel'))
        seconds(drives['intervalSeconds'], fields)
        for size in ('large', 'small'):
            integer(drives[size], 1, 8)
        label(drives['allLabel'])
        roots.add('page')
    if 'entityPicker' in pc:
        require(kind == 'homeassistant', 'entity selection requires the entity provider.')
        picker = pc['entityPicker']
        keys(picker, ('url', 'token', 'connect', 'refresh', 'group', 'item', 'empty', 'unavailable'))
        for value in picker.values():
            label(value)
    if 'values' in pc:
        require('layout' in panel, 'bindings need an installed layout.')
        mappings(pc['values'], roots)
    if 'album' in pc or 'sequence' in core:
        require(kind == 'slideshow' and 'album' in pc and 'sequence' in core
                and panel.get('sources') == {'photos': 'local.photos'} and 'layout' not in panel,
                'image sequences require a local album and both parts of the program.')
        album = pc['album']
        keys(album, ('fit', 'order', 'removeLabel'))
        require(choice(album['fit'], fields) <= {'cover', 'contain'} and
                choice(album['order'], fields) <= {'listed', 'reverse'}, 'invalid image fit or order.')
        label(album['removeLabel'])
        sequence(core['sequence'], fields)
    if 'feedback' in core:
        require(kind == 'homeassistant' and 'layout' in panel, 'feedback needs an entity layout.')
        feedback = core['feedback']
        keys(feedback, ('pulseMs', 'holdMs', 'fadeMs', 'on', 'off', 'opening', 'closing'))
        integer(feedback['pulseMs'], 80, 1200)
        integer(feedback['holdMs'], 200, 5000)
        integer(feedback['fadeMs'], 80, 1000)
        for key in ('on', 'off', 'opening', 'closing'):
            label(feedback[key], 32)
    require(len(json.dumps(program, allow_nan=False).encode()) <= 24576, 'program exceeds 24 KiB.')


def require_version(widgets, version):
    if any({'swipe','progress'}.intersection(w.get('studio', {}).get('program', {}).get('pc', {}).get('audio', {}).get('library', {}))
           for w in widgets):
        require(version >= (0,53,3), 'Audio swipe and progress options require Studio 0.53.3 or later.')
    if any('library' in w.get('studio', {}).get('program', {}).get('pc', {}).get('audio', {}) for w in widgets):
        require(version >= (0,53,0), 'audio libraries require Studio 0.53.0 or later.')
    if any('setup' in w.get('studio', {}).get('program', {}).get('pc', {}).get('audio', {}) for w in widgets):
        require(version >= (0,52,99), 'audio setup requires Studio 0.52.99 or later.')
    if any('audio' in w.get('studio', {}).get('program', {}).get('pc', {}) for w in widgets):
        require(version >= (0,52,97), 'audio requires Studio 0.52.97 or later.')
    if any('program' in w.get('studio', {}) for w in widgets):
        require(version >= MIN_STUDIO, 'requires Studio 0.52.95 or later.')


def validate_desktop(manifest):
    """Fixed host capabilities, declared by the same signed APK as the Core app."""
    if 'desktop' not in manifest:
        return
    require(manifest.get('type') == 'corebar-app', 'desktop bindings require an APK.')
    version = manifest.get('compatibility', {}).get('minStudioVersion', '')
    require(isinstance(version, str) and re.fullmatch(r'\d+\.\d+\.\d+', version) and
            tuple(map(int, version.split('.'))) >= MIN_STUDIO, 'desktop bindings require Studio 0.52.95+.')
    config = manifest['desktop']
    keys(config, ('api', 'help'), ('activity', 'presence'))
    integer(config['api'], 1, 1)
    label(config['help'], 600)
    if 'activity' in config:
        watch = config['activity']
        keys(watch, ('intervalSeconds', 'bindings'))
        integer(watch['intervalSeconds'], 5, 60)
        allowed = {f['key'] for f in manifest.get('settings', {}).get('fields', [])
                   if f.get('type') == 'boolean' and f.get('default') is False}
        bindings = watch['bindings']
        require(isinstance(bindings, dict) and 1 <= len(bindings) <= 16 and bindings.keys() <= allowed,
                'each activity requires an opt-in boolean that defaults to off.')
        for key, name in bindings.items():
            require(NAME.fullmatch(key) and key not in ('constructor', 'prototype')
                    and isinstance(name, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._ +()-]{0,95}', name)
                    and name == name.strip(), 'use a plain executable name, never a path or a command.')
    if 'presence' in config:
        # The existing presence service provisions device privileges. Never grant them
        # to a new package through a declaration.
        android = manifest.get('android', {})
        require(manifest.get('original_id', manifest.get('id')) == 'qlerup.core.pc-standby' and
                android.get('packageId') == 'dk.qlerup.corestandby' and
                android.get('signerSha256') == 'd336c808d454d6d9737e9663a1514da3c21ae572f605916cc3972ce49290c8ea',
                'presence requires the approved provider identity.')
        keys(config['presence'], ('reconnectSeconds',))
        integer(config['presence']['reconnectSeconds'], 5, 20)
        require(config['presence']['reconnectSeconds'] % 5 == 0, 'use a multiple of five seconds.')


def inspect_desktop(path, manifest):
    validate_desktop(manifest)
    with zipfile.ZipFile(path) as archive:
        entries = [info for info in archive.infolist() if info.filename == 'assets/studio-desktop.json']
        if not entries and 'desktop' not in manifest:
            return
        require('desktop' in manifest and len(entries) == 1 and entries[0].file_size <= 8192,
                'include one bounded assets/studio-desktop.json matching manifest.desktop.')
        config = json.loads(archive.read(entries[0]))
        validate_desktop(dict(manifest, desktop=config))
        require(config == manifest['desktop'], 'the signed desktop descriptor differs from the manifest.')
