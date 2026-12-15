"""App-owned, declarative Studio panels for trusted widget renderers."""
import copy
import json
import re
from drive_names import valid_drive
from app_settings_contract import validate_schema, validate_value


import program_contract

MIN_VERSION = (0, 49, 0)
SETTINGS = {
    'homeassistant': {'hideDisplayName': ('boolean', None)},
    'clock': {'hourFormat': ('choice', {'12', '24'}), 'showSeconds': ('boolean', None), 'showDate': ('boolean', None)},
    'disk': {'drive': ('string', None)},
    **{kind: {'kind': ('choice', {'cpu', 'memory', 'gpu'})} for kind in ('cpu', 'memory', 'gpu')},
    'bambu': {
        'primary': ('choice', {'progress', 'state', 'remaining', 'temperature'}),
        'secondary': ('choice', {'remaining', 'state', 'job', 'layers', 'temperature', 'none'}),
        'expandedSlots': ('integer', None),
        **{key: ('boolean', None) for key in ('showJob', 'showTemperatures', 'showLayers', 'showRemaining', 'showControls', 'liquidMotion', 'printAlerts', 'wakeOnAlert')},
    },
}
CONNECTION_FIELDS = {
    'bambu-lan': {'name': 'string', 'host': 'string', 'serial': 'string', 'code': 'secret', 'controls': 'boolean', 'model': 'choice'},
}
for _settings in SETTINGS.values():
    _settings['preset'] = ('choice', None)


def _text(value, name, limit=100):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or any(ord(c) < 32 for c in value):
        raise ValueError('studio: invalid '+name+'.')



def requires_card_text_alignment(widgets):
    return any('align' in node for widget in widgets
               for size, layout in widget.get('studio', {}).get('layout', {}).items()
               if size in ('large', 'small') and isinstance(layout, list) for node in layout)


def requires_sound_settings(widgets):
    return any('soundSettings' in w.get('studio', {}) for w in widgets)


def requires_settings_tabs(widgets):
    return any('tabs' in w.get('studio', {}).get('settings', {}) for w in widgets)


def requires_press_feedback(widgets):
    def uses_pulse(nodes):
        return any(node.get('feedback') == 'pulse' or uses_pulse(node.get('children', [])) for node in nodes)
    return any(uses_pulse(layout.get('elements', []) if isinstance(layout, dict) else layout)
               for widget in widgets for layout in widget.get('studio', {}).get('layout', {}).values())

def requires_notification_runtime(widgets):
    for widget in widgets:
        panel = widget.get('studio', {})
        if 'notifications' in panel:
            return True
        if any(len(note) == 3 for notes in panel.get('sounds', {}).values() for note in notes):
            return True
    return False


def validate(descriptor, kind):
    if not isinstance(descriptor, dict) or set(descriptor)-{'api', 'settings', 'help', 'connection', 'sources', 'presentation', 'layout','sounds','notifications','soundSettings','live','program'} or type(descriptor.get('api')) is not int or descriptor['api'] not in (1, 2):
        raise ValueError('studio: use declarative panel API 1; code and custom transports are unsupported.')
    if not {'settings', 'connection'} & set(descriptor) and not (descriptor['api']==2 and 'layout' in descriptor):
        raise ValueError('studio: declare settings or a connection panel.')
    if 'live' in descriptor:
        live = descriptor['live']
        if (kind != 'scene' or descriptor['api'] != 2 or 'layout' not in descriptor
                or not isinstance(live, dict) or set(live) - {'api','interval','secretLabel','expandedSlots','pageSeconds','desktop','swipe','changes'}
                or type(live.get('api')) is not int or live['api'] != 1):
            raise ValueError('Live API 1 requires a bundled scene layout.')
        for key, default, low, high in [('interval', None, 30, 3600), ('expandedSlots', 3, 2, 5), ('pageSeconds', 10, 3, 120)]:
            v = live.get(key, default)
            if type(v) is not int or not low <= v <= high:
                raise ValueError('Invalid live widget ' + key)
        if 'swipe' in live or 'changes' in live:
            if 'desktop' not in live or type(live.get('swipe',False)) is not bool:
                raise ValueError('Live interactions require a desktop source.')
            if live.get('swipe') and 'expanded' not in descriptor['layout']:
                raise ValueError('Swipe requires an expanded scene.')
        if 'desktop' in live:
            if 'secretLabel' in live:
                raise ValueError('Choose a single live transport.')
            from desktop_contract import validate as validate_desktop
            validate_desktop(live['desktop'],descriptor.get('settings',{}).get('fields',[]))
            if 'changes' in live:
                changes = live['changes']
                toggles = {f['key'] for f in descriptor['settings']['fields'] if f.get('type')=='boolean'}
                if not isinstance(changes,dict) or not 1<=len(changes)<=4:
                    raise ValueError('Declare one to four live changes.')
                for event, rule in changes.items():
                    if (not isinstance(rule,dict) or set(rule)!={'metric','enabled'}
                            or rule['metric'] not in live['desktop']['metrics']
                            or rule['enabled'] not in toggles or event not in descriptor.get('notifications',{})):
                        raise ValueError('Bind each live change to a metric, boolean field and notification.')
        label = live.get('secretLabel', 'Secret')
        if not isinstance(label, str) or not 1 <= len(label.strip()) <= 80 or not label.isprintable():
            raise ValueError('Invalid connection label.')
    if 'layout' in descriptor:
        if descriptor['api'] != 2:raise ValueError('Widget layouts require panel API 2.')
        from scene_contract import validate as validate_layout
        validate_layout(descriptor['layout'])
    if 'sounds' in descriptor:
        sounds=descriptor['sounds']
        if descriptor['api']!=2 or not isinstance(sounds,dict) or not 1<=len(sounds)<=16:
            raise ValueError('Invalid package sounds.')
        for event, sequence in sounds.items():
            if not re.fullmatch('[a-z][a-z0-9_.]{0,63}',event) or not isinstance(sequence,list) or not 1<=len(sequence)<=32:
                raise ValueError('Invalid package sound sequence.')
            for note in sequence:
                if (not isinstance(note, list) or len(note) not in (2, 3)
                        or type(note[0]) not in (float, int) or not 0 <= note[0] <= 8000
                        or type(note[1]) is not int or not 1 <= note[1] <= 580
                        or (len(note) == 3 and note[2] != 'bell')):
                    raise ValueError('Sound notes require frequency, milliseconds and an optional bell timbre.')
            if sum(note[1] for note in sequence)>580:raise ValueError('A package sound must fit the audio buffer.')
    if 'notifications' in descriptor:
        events = descriptor['notifications']
        if descriptor['api'] != 2 or not isinstance(events, dict) or not 1 <= len(events) <= 16:
            raise ValueError('Invalid package notifications.')
        for event, notification in events.items():
            if (not re.fullmatch('[a-z][a-z0-9_.]{0,63}', event)
                    or not isinstance(notification, dict) or set(notification) != {'title', 'message', 'kind'}
                    or notification['kind'] not in ('info', 'success', 'warning')):
                raise ValueError('Invalid package notification.')
            _text(notification['title'], 'notification title', 80)
            _text(notification['message'], 'notification message', 200)
            remainder = notification['message'].replace('{source}', '')
            if '{' in remainder or '}' in remainder:
                raise ValueError('Notification messages support only the {source} placeholder.')
    if 'help' in descriptor:
        _text(descriptor['help'], 'help', 2000)
    if 'settings' in descriptor:
        schema = validate_schema(descriptor['settings'])
        allowed = SETTINGS.get(kind, {})
        for field in schema['fields']:
            key = field['key']
            if descriptor['api'] == 2 and key not in allowed:
                if key in {'accent', 'background', 'textColor'} and field['type'] != 'color':
                    raise ValueError('Widget colors must use a color field.')
                if key in {'constructor', 'prototype', '__proto__'}:
                    raise ValueError('Invalid package setting name.')
                continue
            if key not in allowed or field['type'] != allowed[key][0]:
                raise ValueError('studio: unsupported setting for '+str(kind)+': '+key+'.')
            choices = allowed[key][1]
            if choices is not None and not {o['value'] for o in field['options']} <= choices:
                raise ValueError('studio: unsupported choices for '+key+'.')
            if key == 'expandedSlots' and not 2 <= field['min'] <= field['max'] <= 5:
                raise ValueError('studio: expandedSlots must stay between 2 and 5.')
            if key == 'drive' and field['default'] != 'all' and not valid_drive(field['default']):
                raise ValueError('studio: drive default must be all, a Windows drive root or a Linux mount point.')
    if 'soundSettings' in descriptor:
        bindings = descriptor['soundSettings']
        sounds = descriptor.get('sounds', {})
        if descriptor['api'] != 2 or not isinstance(bindings, dict) or not bindings or not set(bindings) <= sounds.keys() or 'silent' in sounds:
            raise ValueError('soundSettings must bind declared event sounds; silent is reserved.')
        fields = {f['key']: f for f in descriptor.get('settings', {}).get('fields', [])}
        for key in bindings.values():
            field = fields.get(key) if isinstance(key, str) else None
            if not field or field['type'] != 'choice' or key in SETTINGS.get(kind, {}):
                raise ValueError('A sound selector must reference a package-owned choice field.')
            if any(option['value'] != 'silent' and option['value'] not in sounds for option in field['options']):
                raise ValueError('Sound choices must name a package sound or silent.')
    if 'sources' in descriptor:
        if kind == 'slideshow':
            photos = next((f for f in schema['fields'] if f['key'] == 'photos'), None) if 'settings' in descriptor else None
            if (descriptor['api'] != 2 or descriptor['sources'] != {'photos': 'local.photos'}
                    or not photos or photos['type'] != 'string' or photos['default'] != '' or photos['maxLength'] != 2048):
                raise ValueError('A slideshow requires an empty photos string field with maxLength 2048 and local.photos source.')
        elif kind != 'disk' or descriptor['sources'] != {'drive': 'pc.drives'} or not any(f['key'] == 'drive' for f in descriptor.get('settings', {}).get('fields', [])):
            raise ValueError('studio: unsupported setting source.')
    if 'connection' in descriptor:
        connection = descriptor['connection']
        keys = {'provider', 'key', 'label', 'title', 'manageLabel', 'itemLabel', 'setupHelp', 'fields'}
        if not isinstance(connection, dict) or (set(connection) - {'tab'}) != keys:
            raise ValueError('studio: invalid connection panel properties.')
        if 'tab' in connection and connection['tab'] not in [t['id'] for t in descriptor.get('settings', {}).get('tabs', [])]:
            raise ValueError('studio: connection.tab must reference a declared settings tab.')
        if not isinstance(connection['provider'], str) or connection['provider'] not in CONNECTION_FIELDS or kind != 'bambu' or connection['provider'] != 'bambu-lan' or connection['key'] != 'printerId':
            raise ValueError('studio: connection provider is not supported by this widget renderer.')
        for key in ('label', 'title', 'manageLabel', 'itemLabel', 'setupHelp'):
            _text(connection[key], key, 2000 if key == 'setupHelp' else 100)
        fields = connection['fields']
        expected = CONNECTION_FIELDS[connection['provider']]
        if not isinstance(fields, list) or len(fields) not in (len(expected), len(expected)-1):
            raise ValueError('studio: declare every provider connection field exactly once.')
        seen = set()
        for field in fields:
            if not isinstance(field, dict) or set(field)-{'key', 'label', 'type', 'maxLength', 'required', 'help', 'options'}:
                raise ValueError('studio: invalid connection field.')
            key = field.get('key')
            if not isinstance(key, str) or key not in expected or key in seen or field.get('type') != expected[key]:
                raise ValueError('studio: connection fields must match the trusted provider contract.')
            seen.add(key)
            _text(field.get('label'), 'field label')
            if 'help' in field:
                _text(field['help'], 'field help', 500)
            if 'required' in field and type(field['required']) is not bool:
                raise ValueError('studio: required must be a boolean.')
            if field['type'] == 'choice':
                options = field.get('options')
                if not isinstance(options, list) or not 1 <= len(options) <= 32:
                    raise ValueError('studio: invalid printer model choices.')
                choices = set()
                for option in options:
                    from widget_presentation import identifier
                    if not isinstance(option, dict) or set(option) != {'value', 'label'} or not identifier(option['value']) or option['value'] in choices:
                        raise ValueError('studio: unsupported printer model.')
                    choices.add(option['value'])
                    _text(option['label'], 'model label')
                if 'maxLength' in field:
                    raise ValueError('studio: choice fields cannot have maxLength.')
            elif 'options' in field:
                raise ValueError('studio: options require a choice field.')
            elif field['type'] == 'boolean':
                if 'maxLength' in field:
                    raise ValueError('studio: boolean fields cannot have maxLength.')
            elif type(field.get('maxLength')) is not int or not 1 <= field['maxLength'] <= 2048:
                raise ValueError('studio: specify a bounded connection field length.')
        if seen != set(expected) and seen != set(expected)-{'model'}:
            raise ValueError('studio: declare every provider connection field exactly once.')
    if 'presentation' in descriptor:
        from widget_presentation import validate as validate_presentation
        validate_presentation(descriptor['presentation'], descriptor)
    if 'program' in descriptor:
        program_contract.validate(descriptor, kind)
    panel = {k:v for k,v in descriptor.items() if k != 'program'}
    if len(json.dumps(panel, allow_nan=False).encode()) > 32768:
        raise ValueError('studio: panel descriptor exceeds 32 KiB.')
    return copy.deepcopy(descriptor)


def legacy_bambu():
    """Compatibility only: new app releases carry this data in their package."""
    choices = lambda key, label, default, options: dict(key=key, label=label, type='choice', default=default, options=[dict(value=v, label=t) for v, t in options])
    fields = [
        choices('primary', 'Main reading', 'progress', [('progress', 'Print progress'), ('state', 'Printer status'), ('remaining', 'Time remaining'), ('temperature', 'Nozzle temperature')]),
        choices('secondary', 'Secondary reading', 'remaining', [('remaining', 'Time remaining'), ('state', 'Printer status'), ('job', 'Job name'), ('layers', 'Layer count'), ('temperature', 'Nozzle temperature'), ('none', 'None')]),
        dict(key='expandedSlots', label='Size when unfolded', type='integer', default=3, min=2, max=5, step=1),
    ]
    fields += [dict(key=k, label=label, type='boolean', default=True) for k, label in [
        ('showJob', 'Job name'), ('showTemperatures', 'Temperatures'), ('showLayers', 'Layer count'),
        ('showRemaining', 'Time remaining'), ('showControls', 'Printer controls'), ('liquidMotion', 'Liquid unfold animation')]]
    connection = dict(provider='bambu-lan', key='printerId', label='Printer', title='Bambu printers', manageLabel='Manage printers', itemLabel='printer',
        setupHelp='Find the IP, serial and LAN access code in the printer network settings. The PC and printer need LAN access. Some firmware requires Developer Mode for controls.',
        fields=[dict(key=k, label=label, type=kind, **({'maxLength':limit} if limit else {}), required=k not in ('controls',)) for k, label, kind, limit in [
            ('name', 'Printer name', 'string', 48), ('host', 'Printer IP address', 'string', 48), ('serial', 'Printer serial number', 'string', 32),
            ('code', '8-character LAN access code', 'secret', 8), ('controls', 'Enable pause, resume, stop and light', 'boolean', None)]])
    return dict(api=1, settings=dict(api=1, fields=fields), connection=connection,
        help='Display preferences apply to this widget. Printer connections and access codes stay on this PC. Enable controls in Manage printers. Unfolding moves neighboring cards, then restores them on close.')


def legacy_descriptor(widget):
    kind = widget.get('kind')
    if kind == 'bambu':
        return legacy_bambu()
    if kind == 'clock':
        fields = [dict(key='hourFormat', label='Time format', type='choice', default='24', options=[dict(value='24', label='24 hours'), dict(value='12', label='12 hours')])]
        fields += [dict(key=k, label=label, type='boolean', default=True) for k, label in [('showSeconds', 'Show seconds'), ('showDate', 'Show date')]]
        return dict(api=1, settings=dict(api=1, fields=fields))
    if kind == 'disk':
        return dict(api=1, settings=dict(api=1, fields=[dict(key='drive', label='Drive', type='string', default='all', maxLength=128)]), sources={'drive': 'pc.drives'},
            help='Shows two drives at a time. With more than two drives, the card switches to the next pair every 6 seconds.')
    if kind in ('cpu', 'memory', 'gpu') and widget.get('kindOptions'):
        labels = dict(cpu='CPU usage', memory='RAM usage', gpu='GPU usage')
        return dict(api=1, settings=dict(api=1, fields=[dict(key='kind', label='Show', type='choice', default=kind, options=[dict(value=k, label=labels[k]) for k in widget['kindOptions']])]))
    return None


def legacy_descriptors():
    return {kind: legacy_descriptor(dict(kind=kind, **({'kindOptions': ['cpu', 'memory', 'gpu']} if kind in ('cpu', 'memory', 'gpu') else {}))) for kind in ('clock', 'disk', 'bambu', 'cpu', 'memory', 'gpu')}


def resolve(widget):
    descriptor = widget.get('studio')
    if descriptor is None:
        descriptor = legacy_descriptor(widget)
    return validate(descriptor, widget.get('kind')) if descriptor is not None else None

def apply_installed_settings(specs, records):
    """Resolve each placed card using its installed Studio package, including upgrades."""
    widgets = {(record.get('id'), widget.get('id')): widget for record in records.values()
               for widget in record.get('widgets', [])}
    for spec in specs.values():
        template = widgets.get((spec.get('packageId'), spec.get('widgetKey')), {})
        panel = template.get('studio', {})
        for key in ('_program', '_sequence', '_feedback'):
            spec.pop(key, None)
        if panel.get('api') != 2:
            continue
        if 'live' in panel:
            spec['expandedSlots'] = panel['live'].get('expandedSlots', 3)
        renderer_fields = SETTINGS.get(template['kind'], {})
        saved = spec.get('packageSettings', {})
        if not isinstance(saved, dict):
            raise ValueError('Invalid saved widget settings.')
        custom = {}
        for field in panel.get('settings', {}).get('fields', []):
            key = field['key']
            if key in renderer_fields or key in ('background', 'textColor', 'accent'):
                spec[key] = validate_value(field, spec.get(key, field['default']))
            else:
                custom[key] = validate_value(field, saved.get(key, field['default']))
        spec['packageSettings'] = custom
        if 'program' in panel:
            import package_program
            if spec.get('kind') not in [template['kind'], *template.get('kindOptions', [])]:
                raise ValueError('This placement does not match the installed widget.')
            package_program.bind(spec, panel, template['kind'])
