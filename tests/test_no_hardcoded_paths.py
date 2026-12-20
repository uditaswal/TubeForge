"""Guard: code and config must derive paths from the project root, never from a literal home or checkout path.

The project folder has moved before (``~/docker/tubeforge`` to ``~/docker/projects/tubeforge``) and every literal path broke.
Use ``Path(__file__).resolve().parents[N]`` for repo paths, ``Path.home()`` for per-user scratch, and relative mounts or env vars in compose.
Docs, examples, tests and generated data are exempt: they record history and may quote paths.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKED = ('src/', 'scripts/', 'config/', 'migrations/')
SUFFIXES = {'.py', '.sh', '.yaml', '.yml', '.toml', '.service', '.socket', '.cfg', '.ini'}
LITERAL = re.compile(r'/home/[a-z_][a-z0-9_-]*/')


def tracked_files():
    out = subprocess.run(['git', 'ls-files'], cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    for name in out:
        path = Path(name)
        if path.suffix in SUFFIXES and (name.startswith(CHECKED) or '/' not in name):
            yield name


def test_code_and_config_have_no_literal_home_paths():
    offenders = []
    for name in tracked_files():
        try:
            text = (ROOT / name).read_text(encoding='utf-8')
        except (OSError, UnicodeDecodeError):
            continue
        for number, line in enumerate(text.splitlines(), 1):
            if LITERAL.search(line):
                offenders.append(f'{name}:{number}: {line.strip()[:100]}')
    assert not offenders, 'literal /home/<user>/ paths found (derive from the project root instead):\n' + '\n'.join(offenders)
