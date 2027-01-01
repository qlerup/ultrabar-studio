"""Immutable PC-local playlists. Profiles contain only a snapshot identifier."""
import hashlib
import json
import re
import secrets
from pathlib import Path

from flask import jsonify, request


def key(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{64}', value):
        raise ValueError
    return value


def store(directory, data, suffix):
    raw = json.dumps(data, ensure_ascii=False).encode()
    digest = hashlib.sha256(raw).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    file = directory / (digest + suffix)
    if not file.exists():
        temp = directory / (secrets.token_hex(16) + '.tmp')
        temp.write_bytes(raw)
        temp.replace(file)
    return digest


def read(directory, digest, suffix):
    return json.loads((directory / (key(digest) + suffix)).read_bytes())


def playable(file):
    return file.suffix.lower() in ('.wav', '.mp3') and not file.is_symlink() and file.is_file()


def source(directory, item):
    if 'legacy' in item:
        file = directory / (key(item['legacy']) + '.mp3')
    else:
        folder = Path(read(directory, item['folder'], '.folder'))
        name = item['file']
        if not name or Path(name).name != name or ':' in name or '\\' in name:
            raise ValueError
        file = folder / name
    if not playable(file):
        raise ValueError
    return file


def load(directory, values):
    if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
        raise ValueError('Invalid audio references.')
    if values and values[0].startswith('board:'):
        try:
            return read(directory, values[0][6:], '.board')
        except OSError as exc:
            raise ValueError('Audio library missing on this PC.') from exc
    items = []
    for value in values:
        if value:
            digest, _, label = value.partition('|')
            items.append(dict(legacy=key(digest), name=label or 'Clip'))
    return dict(folder='', items=items)


def contents(board, group):
    if group == -1:
        return board['items']
    if type(group) is not int or group < 0:
        raise ValueError
    return board['items'][group]['items']


def mutate(directory, board, data):
    action = data['action']
    group = data.get('group', -1)
    items = contents(board, group)
    i = data.get('index', 0)
    if type(i) is not int or i < 0:
        raise ValueError
    if action == 'add':
        name = data['file']
        item = dict(folder=board['folder'], file=name, name=Path(name).stem[:48])
        source(directory, item)
        items.insert(data.get('at', len(items)), item)
    elif action in ('group', 'rename'):
        name = data['name'].strip()[:48]
        if not name or not name.isprintable():
            raise ValueError
        if action == 'group':
            board['items'].append(dict(name=name, items=[]))
        else:
            items[i]['name'] = name
    elif action == 'remove':
        items[i:i+1] = items[i].get('items', [])
    elif action == 'move':
        target = data.get('target', group)
        dest = contents(board, target)
        if target != -1 and 'items' in items[i]:
            raise ValueError
        item = items.pop(i)
        dest.insert(data.get('at', len(dest)), item)
    else:
        raise ValueError


def register(server):
    directory = server.DATA_DIR / 'audio'

    @server.app.post('/api/audio/library')
    def library():
        data = request.get_json()
        try:
            values = data['values']
            board = load(directory, values)
            action = data['action']
            result = dict(board=board)
            if action == 'choose':
                picker = getattr(server, 'audio_folder_picker', None)
                if not picker:
                    return jsonify(error='Open Studio on the desktop to choose a folder.'), 400
                selected = picker()
                if not selected:
                    return jsonify(cancelled=True)
                board['folder'] = store(directory, str(Path(selected[0]).resolve()), '.folder')
            if action in ('load', 'choose'):
                if board['folder']:
                    folder = Path(read(directory, board['folder'], '.folder'))
                    result['label'] = folder.name or folder.anchor
                    try:
                        result['files'] = sorted((p.name for p in folder.iterdir()
                                                  if playable(p) and ':' not in p.name and '\\' not in p.name),
                                                 key=str.casefold)
                    except OSError:
                        result['warning'] = 'Folder unavailable. Reconnect it or choose another.'
            else:
                mutate(directory, board, data)
            if action != 'load':
                result['value'] = 'board:' + store(directory, board, '.board')
            return jsonify(result)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError, OSError, OverflowError):
            return jsonify(error='Cannot open this selection. Check the local files and try again.'), 400


class Pages:
    def __init__(self, directory, settings, audio):
        self.directory = directory
        self.board = load(directory, [settings[k] for k in audio['clips']])
        self.fields = list(audio['clips'])
        nav = audio['library']
        self.swipe = nav.get('swipe') is True
        self.progress = nav.get('progress')
        self.boxes = [audio['stop'], *audio['clips'].values(), nav['previous'], nav['next'], nav['home']]
        self.root_page = 0
        self.show(-1, 0)

    def show(self, group, page):
        items = contents(self.board, group)
        size = len(self.fields)
        count = max(1, (len(items) + size - 1) // size)
        self.group = group
        self.page = page % count
        self.start = self.page * size
        self.visible = items[self.start:self.start + size]
        self.pads = dict(token=secrets.token_hex(16), boxes=self.boxes)
        if self.progress:
            self.pads['progress'] = self.progress
        if self.swipe and count > 1:
            self.pads.update(previous=size + 1, next=size + 2)
        self.labels = {k: '' for k in self.fields}
        for field, item in zip(self.fields, self.visible):
            self.labels[field] = '|' + ('[+] ' if 'items' in item else '') + item['name']
        self.labels['audioPage'] = f'{self.page+1} / {count}'
        self.labels['audioGroup'] = 'All sounds' if group == -1 else self.board['items'][group]['name']

    def select(self, index):
        n = len(self.fields)
        if index in (n+1, n+2):
            self.show(self.group, self.page + (-1 if index == n+1 else 1))
        elif index == n+3:
            self.show(-1, self.root_page if self.group != -1 else 0)
        elif 1 <= index <= len(self.visible):
            item = self.visible[index-1]
            if 'items' in item:
                self.root_page = self.page
                self.show(self.start + index-1, 0)
            else:
                return source(self.directory, item)
