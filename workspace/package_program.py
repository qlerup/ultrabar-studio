"""Interpret reviewed package data on the PC and compile the selected Core tracks."""
import hashlib
import math
import re

from program_contract import validate


def resolve(value, settings):
    return settings[value[1:]] if isinstance(value, str) and value.startswith('$') else value


def bind(spec, panel, kind):
    """Only installed package data can supply instructions, never an edited profile."""
    validate(panel, kind)
    program = panel['program']
    spec['_program'] = program['pc']
    if 'audio' in spec['_program']:
        spec['expandedSlots'] = spec['_program']['audio']['slots']
    core = program.get('core', {})
    if 'feedback' in core:
        spec['_feedback'] = core['feedback']
    if 'sequence' in core:
        seq = core['sequence']
        settings = spec['packageSettings']
        spec['_sequence'] = dict(intervalMs=1000 * resolve(seq['intervalSeconds'], settings),
                                 effect=seq['effects'][resolve(seq['effect'], settings)])


def media(specs):
    """Map opaque, per-encoding frame IDs back to approved local image hashes."""
    from widget_images import slideshow_hashes
    sources = {}
    for spec in specs.values():
        if spec.get('kind') != 'slideshow':
            continue
        photos = slideshow_hashes(spec)
        settings = spec.get('packageSettings', {})
        album = spec.get('_program', {}).get('album', {})
        fit = resolve(album.get('fit', 'cover'), settings)
        if resolve(album.get('order'), settings) == 'reverse':
            photos.reverse()
        ids = []
        for digest in photos:
            key = digest if fit == 'cover' else hashlib.sha256((fit + ':' + digest).encode()).hexdigest()
            sources[key] = (digest, fit)
            ids.append(key)
        # Work only on runtime copies. Drafts always retain original hashes/order.
        spec['packageSettings'] = {**settings, 'photos': ','.join(ids)}
    return sources


def numeric(value):
    return type(value) in (float, int) and abs(value) <= 1e15


def evaluate(expr, context):
    if isinstance(expr, str) and expr.startswith('@'):
        value = context
        for part in expr[1:].split('.'):
            if isinstance(value, dict):
                value = value.get(part)
            elif isinstance(value, (list, tuple)) and part.isdigit() and int(part) < len(value):
                value = value[int(part)]
            else:
                return None
        return value[:256] if isinstance(value, str) else value
    if not isinstance(expr, list):
        return expr
    op = expr[0]
    if op == 'if':
        return evaluate(expr[2 if evaluate(expr[1], context) else 3], context)
    if op == 'match':
        key = evaluate(expr[1], context)
        for i in range(2, len(expr)-1, 2):
            if key == evaluate(expr[i], context):
                return evaluate(expr[i+1], context)
        return evaluate(expr[-1], context)
    args = [evaluate(item, context) for item in expr[1:]]
    first = args[0]
    if op == 'eq':
        return first == args[1]
    if op == 'not':
        return not first
    if op == 'all':
        return all(args)
    if op == 'any':
        return any(args)
    if op == 'first':
        return next((v for v in args if v is not None and v != ''), None)
    if op == 'concat':
        return ''.join(str(v) for v in args if isinstance(v, str) or numeric(v))[:256]
    if op == 'has':
        return isinstance(first, (tuple, list, dict)) and isinstance(args[1], str) and args[1] in first
    if op == 'number':
        return numeric(first)
    if op == 'flags':
        if not isinstance(first, list):
            return {}
        return {key: True for key in first[:64] if isinstance(key, str) and re.fullmatch('[a-z_]{1,64}', key)}
    if op == 'rgb':
        if isinstance(first, (list, tuple)) and len(first) == 3 and all(type(n) is int and 0 <= n <= 255 for n in first):
            return '#%02x%02x%02x' % tuple(first)
        return None
    if not all(numeric(v) for v in args):
        return None
    if op in ('round', 'fixed'):
        digits = args[1] if len(args) > 1 else 0
        if type(digits) is not int or not 0 <= digits <= 6:
            return None
        if op == 'fixed':
            return f'{first:.{digits}f}'
        return round(first, digits) if digits else round(first)
    if op == 'floor':
        return math.floor(first)
    if op == 'clamp':
        return max(args[1], min(args[2], first))
    other = args[1]
    if op in ('mod', 'div') and not other:
        return None
    result = {'sub': lambda: first - other, 'mul': lambda: first * other,
              'div': lambda: first / other, 'mod': lambda: first % other}[op]()
    return result if numeric(result) else None


def readings(spec, metrics, printer, title, now, small):
    pc = spec['_program']
    settings = {**{k: v for k, v in spec.items() if not k.startswith('_')}, **spec.get('packageSettings', {})}
    values = {}
    # Only public readings enter this context. No connections, tokens or local paths.
    context = dict(settings=settings, card=dict(title=title, small=small), metrics=metrics,
                   printer=printer, entity=spec.get('haState') or {},
                   live=spec.get('_live', {'status': 'offline'}), values=values)
    if 'drives' in pc:
        paging = pc['drives']
        selected = spec.get('drive', 'all')
        disks = [row for row in metrics.get('disks', []) if isinstance(row, dict)
                 and (selected == 'all' or row.get('name') == selected)
                 and (not spec.get('drives') or row.get('name') in spec['drives'])]
        size = paging['small' if small else 'large']
        index = int(now // resolve(paging['intervalSeconds'], settings)) % max(1, math.ceil(len(disks) / size))
        context['page'] = disks[index * size:(index + 1) * size]
    for name, expr in pc['values']:
        values[name] = evaluate(expr, context)
    return values
