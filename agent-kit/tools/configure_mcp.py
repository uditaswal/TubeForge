#!/usr/bin/env python3
"""Register the shared read-only media tools without replacing existing servers."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import tomllib


def servers(home, earshot):
    runtime = home / '.local/share/uv/tools/earshot/bin/python'
    tool_root = home / '.local/share/tubeforge-agent-kit/tools'
    env = {'EARSHOT_THREADS': '1', 'EARSHOT_OFFLINE': '1', 'OPENBLAS_NUM_THREADS': '1',
           'NUMBA_CACHE_DIR': str(home / '.cache/tubeforge-agent-kit/numba')}
    return {'earshot': {'command': str(earshot), 'args': ['mcp'], 'env': env},
            'openverse': {'command': str(runtime), 'args': [str(tool_root / 'openverse.py'), 'mcp']}}


def add_codex(path, desired):
    original = path.read_text() if path.exists() else ''
    data = tomllib.loads(original)
    blocks = []
    for name, spec in desired.items():
        current = data.get('mcp_servers', {}).get(name)
        if current is not None:
            if current != spec:
                raise ValueError(f'Existing Codex server {name} differs; preserving it')
            continue
        blocks.extend([f'\n[mcp_servers.{name}]', 'command = ' + json.dumps(spec['command']),
                       'args = ' + json.dumps(spec['args'])])
        if spec.get('env'):
            blocks.append(f'[mcp_servers.{name}.env]')
            blocks.extend(key + ' = ' + json.dumps(value) for key, value in spec['env'].items())
    if not blocks:
        return
    updated = original.rstrip() + '\n' + '\n'.join(blocks) + '\n'
    tomllib.loads(updated)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text() != original:
        raise ValueError('Codex config changed concurrently; preserving it')
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o600
    with tempfile.NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as handle:
        temporary = Path(handle.name)
        handle.write(updated)
    os.chmod(temporary, mode)
    os.replace(temporary, path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--home', type=Path, default=Path.home())
    args = parser.parse_args()
    home = args.home.resolve()
    earshot = home / '.local/bin/earshot'
    desired = servers(home, earshot)
    if not args.apply:
        print(json.dumps({'mcpServers': desired}, indent=2))
        return
    if not earshot.is_file() or not Path(desired['openverse']['command']).is_file():
        raise ValueError('Install the pinned Earshot MCP runtime before registering servers')
    claude = shutil.which('claude')
    if claude is None:
        raise ValueError('Claude CLI is missing; no configuration was changed')
    path = home / '.claude.json'
    existing = json.loads(path.read_text()).get('mcpServers', {}) if path.exists() else {}
    codex_path = home / '.codex/config.toml'
    codex = tomllib.loads(codex_path.read_text()).get('mcp_servers', {}) if codex_path.exists() else {}
    for name, spec in desired.items():
        for label, current in [('Claude', existing.get(name)), ('Codex', codex.get(name))]:
            if current is not None and any(current.get(key) != spec.get(key) for key in ('command', 'args', 'env') if key in spec):
                raise ValueError(f'Existing {label} server {name} differs; preserving it')
    destination = Path(desired['openverse']['args'][0])
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(Path(__file__).with_name('openverse.py'), destination)
    Path(desired['earshot']['env']['NUMBA_CACHE_DIR']).mkdir(parents=True, exist_ok=True)
    add_codex(codex_path, desired)
    for name, spec in desired.items():
        if name in existing:
            continue
        command = [claude, 'mcp', 'add', name, '--scope', 'user', '--transport', 'stdio']
        for key, value in spec.get('env', {}).items():
            command.extend(['--env', key + '=' + value])
        command.extend(['--', spec['command'], *spec['args']])
        subprocess.run(command, check=True, timeout=60, stdout=subprocess.DEVNULL)
    print(json.dumps({'configured': list(desired), 'agents': ['codex', 'claude'], 'secrets_written': False}))


if __name__ == '__main__':
    main()
