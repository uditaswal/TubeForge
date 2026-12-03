#!/usr/bin/env python3
"""Verify once, install one shared snapshot, and link it into agent skill roots."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[2]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inside(root, relative):
    path = root / relative
    if Path(relative).is_absolute() or '..' in Path(relative).parts or not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f'Path escapes collection: {relative}')
    return path


def verified_entries(root):
    kit = root / 'agent-kit'
    catalog = json.loads((kit / 'catalog.json').read_text())
    entries = []
    for entry in catalog['entries']:
        manifest = inside(kit, entry['manifest'])
        if sha(manifest) != entry['manifest_sha256']:
            raise ValueError(f'Manifest changed: {entry["name"]}')
        info = json.loads(manifest.read_text())
        source = inside(root, info['path'])
        for record in info['files']:
            relative, expected = record['path'], record['sha256']
            file = inside(source, relative)
            if file.is_symlink() or not file.is_file() or sha(file) != expected:
                raise ValueError(f'Skill resource changed: {entry["name"]}/{relative}')
        entries.append((entry, info, source))
    return entries


def install(root, home, agents, targets=(), check=False):
    entries = verified_entries(root)
    if check:
        return [{'status': 'verified', 'entries': len(entries)}]
    kit = root / 'agent-kit'
    version = sha(kit / 'catalog.json')[:20]
    cache = home / '.local/share/tubeforge-agent-kit/bundles' / version
    cache.parent.mkdir(parents=True, exist_ok=True)
    if not cache.exists():
        with tempfile.TemporaryDirectory(prefix='install-', dir=cache.parent) as temporary:
            stage = Path(temporary) / 'bundle'
            for entry, info, source in entries:
                if entry['scope'] != 'shared':
                    continue
                for record in info['files']:
                    relative = record['path']
                    target = stage / 'skills' / entry['name'] / relative
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(source / relative, target)
            shutil.copy2(kit / 'catalog.json', stage / 'catalog.json')
            if (kit / 'README.md').is_file():
                shutil.copy2(kit / 'README.md', stage / 'README.md')
            stage.rename(cache)
    # Never trust a pre-existing cache silently, and keep _jutsu next to its callers.
    for entry, info, source in entries:
        if entry['scope'] == 'shared':
            for record in info['files']:
                relative, expected = record['path'], record['sha256']
                target = inside(cache / 'skills' / entry['name'], relative)
                if not target.is_file() or target.is_symlink() or sha(target) != expected:
                    raise ValueError(f'Installed snapshot changed: {entry["name"]}/{relative}')
    roots = list(targets)
    for agent in agents:
        roots.append(home / ('.codex/skills' if agent == 'codex' else '.claude/skills'))
    # Claude may already share the Codex directory; link each physical root once.
    roots = list(dict.fromkeys(Path(path).expanduser().resolve() for path in roots))
    result = []
    for target_root in roots:
        target_root.mkdir(parents=True, exist_ok=True)
        existing = {p.name: p for p in target_root.iterdir() if (p / 'SKILL.md').is_file()}
        synced = target_root / 'synced'
        if synced.is_dir():
            for group in synced.iterdir():
                if group.is_dir():
                    existing.update({p.name: p for p in group.iterdir() if (p / 'SKILL.md').is_file()})
        for entry, info, source in entries:
            if entry['scope'] != 'shared':
                continue
            name = entry['name']
            link = target_root / name
            destination = cache / 'skills' / name
            if link.is_symlink() and link.resolve() == destination:
                status = 'already-linked'
            elif link.is_symlink() and link.resolve().is_relative_to(cache.parent) and link.resolve().name == name:
                # Upgrade only this installer's own versioned links, never an operator's directory.
                with tempfile.TemporaryDirectory(prefix='.skill-link-', dir=target_root) as temporary:
                    replacement = Path(temporary) / name
                    replacement.symlink_to(destination, target_is_directory=True)
                    os.replace(replacement, link)
                status = 'updated-managed-link'
            elif link.exists() or link.is_symlink() or name in existing:
                status = 'preserved-existing'
            else:
                link.symlink_to(destination, target_is_directory=True)
                status = 'linked'
            result.append({'skill': name, 'root': str(target_root), 'status': status})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--home', type=Path, default=Path.home())
    parser.add_argument('--agent', action='append', choices=('claude', 'codex'), default=[])
    parser.add_argument('--target-root', action='append', type=Path, default=[], help='Skill directory used by another coding agent')
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--project-claude', action='store_true', help='Link canonical project skills into this checkout for Claude; never overwrite existing entries')
    args = parser.parse_args()
    results = install(args.root.resolve(), args.home.resolve(), args.agent, args.target_root, args.check)
    if args.project_claude and not args.check:
        target_root = args.root / '.claude/skills'
        target_root.mkdir(parents=True, exist_ok=True)
        for entry, info, source in verified_entries(args.root):
            if entry['scope'] == 'project' and entry['kind'] == 'skill':
                link = target_root / entry['name']
                if not link.exists() and not link.is_symlink():
                    link.symlink_to(os.path.relpath(source, target_root), target_is_directory=True)
                    results.append({'skill': entry['name'], 'root': str(target_root), 'status': 'linked-project-canonical'})
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
