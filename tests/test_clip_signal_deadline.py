import json
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from tubeforge.clips import signal_fetch, signals


def test_optional_lookup_accepts_only_object_results():
    assert signal_fetch.run_json([sys.executable, '-c', 'print(\'{"chat": {}}\')'], 5) == {'chat': {}}
    with pytest.raises(ValueError, match='object'):
        signal_fetch.run_json([sys.executable, '-c', "print('[]')"], 5)
    with pytest.raises(RuntimeError, match='lookup failed'):
        signal_fetch.run_json([sys.executable, '-c', 'raise SystemExit(2)'], 5)


def test_deadline_terminates_lookup_and_its_descendants(tmp_path):
    child_pid = tmp_path / 'child.pid'
    code = ("import subprocess,sys,time; "
            "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(60)']); "
            f"open({str(child_pid)!r},'w').write(str(p.pid)); time.sleep(60)")
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        signal_fetch.run_json([sys.executable, '-c', code], 1)
    assert time.monotonic() - started < 5
    pid = int(child_pid.read_text())
    # A killed orphan can briefly remain a zombie until the init process reaps it.
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        proc = Path(f'/proc/{pid}/stat')
        if not proc.exists() or proc.read_text().split()[2] == 'Z':
            break
        time.sleep(.05)
    else:
        pytest.fail('Lookup descendant is still running after the deadline')


def test_timeout_uses_existing_signal_cache_and_forwards_budget_and_cookies(tmp_path, monkeypatch):
    from tubeforge.clips import config
    monkeypatch.setattr(config, 'get_config', lambda: SimpleNamespace(signal_fetch_timeout_seconds=17, youtube_cookies_file='/private/cookies.txt'))
    seen = []
    def fail(url, directory, **options):
        seen.append((url, directory, options))
        raise subprocess.TimeoutExpired('optional lookup', options['timeout'])
    monkeypatch.setattr(signal_fetch, 'fetch', fail)
    cache = tmp_path / 'signals.json'
    cached = {'heatmap': [{'start_time': 20, 'value': .8}]}
    cache.write_text(json.dumps(cached))
    assert signals.load_or_fetch_signals('https://youtu.be/source', cache) == cached
    assert seen[0][2] == {'timeout': 17, 'cookies_file': '/private/cookies.txt'}
    cache.unlink()
    assert signals.load_or_fetch_signals('https://youtu.be/source', cache) is None
    assert not cache.exists()


def test_complete_cached_signals_skip_lookup(tmp_path, monkeypatch):
    cache = tmp_path / 'signals.json'
    cache.write_text('{"chat": {}, "heatmap": []}')
    monkeypatch.setattr(signal_fetch, 'fetch', lambda *a, **k: pytest.fail('unnecessary network lookup'))
    assert signals.load_or_fetch_signals('https://youtu.be/source', cache) == {'chat': {}, 'heatmap': []}
