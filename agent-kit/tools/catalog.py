#!/usr/bin/env python3
"""Build a portable, hash-checked index without loading skill bodies into prompts."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
KIT = ROOT / 'agent-kit'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build():
    manifests = KIT / 'manifests'
    manifests.mkdir(exist_ok=True)
    upstream = {}
    for source in json.loads((KIT / 'upstream-sources.json').read_text()):
        for path in source['paths']:
            name = source['repo'].split('/')[-1] if path == '.' else Path(path).name
            upstream[name] = {'repository': source['repo'], 'revision': source['sha'], 'path': path}
    entries = []
    for parent in (ROOT / '.agents/skills', KIT / 'skills'):
        for folder in sorted(parent.iterdir()):
            if not folder.is_dir():
                continue
            is_skill = (folder / 'SKILL.md').is_file()
            if not is_skill and folder.name != '_jutsu':
                continue
            files = []
            for file in sorted(folder.rglob('*')):
                if file.is_symlink():
                    raise ValueError(f'Unexpected source symlink: {file}')
                if file.is_file() and '__pycache__' not in file.parts:
                    files.append({'path': str(file.relative_to(folder)), 'sha256': digest(file)})
            source = {'path': str(folder.relative_to(ROOT)), 'files': files}
            filename = folder.name + ('-project' if parent == ROOT / '.agents/skills' else '') + '.json'
            output = manifests / filename
            output.write_text(json.dumps(source, indent=2, ensure_ascii=False) + '\n')
            entries.append({'name': folder.name, 'scope': 'project' if parent == ROOT / '.agents/skills' else 'shared',
                            'kind': 'skill' if is_skill else 'resource', 'manifest': str(output.relative_to(KIT)),
                            'manifest_sha256': digest(output), 'source': upstream.get(folder.name, {'repository': 'existing reviewed local/project source'})})
    result = {'format': 1, 'entries': entries}
    (KIT / 'catalog.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps({'skills': sum(e['kind'] == 'skill' for e in entries), 'resources': sum(e['kind'] == 'resource' for e in entries)}))


if __name__ == '__main__':
    build()
