"""Generate the shared release feed after building both installers."""
import hashlib
import json
from pathlib import Path

import updates


def main():
    root = Path(__file__).resolve().parent
    release = root / 'release'
    sections = (root / 'README.md').read_text(encoding='utf-8').split('\n## ', 2)
    assets = []
    checksums = []
    for platform in ('win32', 'linux'):
        path = release / updates.installer_name(updates.VERSION, platform)
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        assets.append(dict(name=path.name, state='uploaded', size=path.stat().st_size,
                           digest='sha256:' + digest))
        checksums.append(f'{digest}  {path.name}\n')
    feed = dict(tag_name='v' + updates.VERSION, draft=False, prerelease=False,
                body=sections[1] if len(sections) > 1 else '', assets=assets)
    (release / 'studio-update.json').write_text(json.dumps(feed, indent=2) + '\n', encoding='utf-8')
    (release / 'SHA256SUMS.txt').write_text(''.join(checksums), encoding='utf-8')


if __name__ == '__main__':
    main()
