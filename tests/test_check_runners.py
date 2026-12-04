"""scripts/check_runners.py tells MATCH, STALE and REJECTED apart using only the runners' no-cost preflight (fake sockets here)."""
import importlib.util
import json
import socket
import threading
from pathlib import Path

from tubeforge.providers.content.kahani_runner import prepare_kahani

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_runners.py"


def load():
    spec = importlib.util.spec_from_file_location("check_runners", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def serve(path: Path, reply):
    server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    server.bind(str(path))
    server.listen(1)

    def run():
        connection, _ = server.accept()
        with connection:
            while connection.recv(65536):
                pass
            connection.sendall(json.dumps(reply).encode())
        server.close()
    threading.Thread(target=run, daemon=True).start()


def test_match_stale_and_rejected(tmp_path, capsys):
    module = load()
    mine = {owner: prepare_kahani(module.probe(owner), max_chars=200_000).prompt_sha256 for owner in ("claude", "codex")}
    serve(tmp_path / "c.sock", {"ok": True, "result": {"package": {}, "provenance": {"prompt_sha256": mine["claude"]}, "usage": {}}, "failure": None})
    serve(tmp_path / "x.sock", {"ok": False, "result": None, "failure": {"code": "invalid_output", "message": "Extra inputs are not permitted"}})
    import sys
    sys.argv = ["check_runners", "--claude-socket", str(tmp_path / "c.sock"), "--codex-socket", str(tmp_path / "x.sock")]
    assert module.main() == 1                                              # a rejected runner is a failed check
    out = capsys.readouterr().out
    assert "claude  MATCH" in out and "codex   REJECTED" in out and "Extra inputs" in out
    serve(tmp_path / "s.sock", {"ok": True, "result": {"package": {}, "provenance": {"prompt_sha256": "0" * 64}, "usage": {}}, "failure": None})
    sys.argv = ["check_runners", "--claude-socket", str(tmp_path / "s.sock"), "--codex-socket", str(tmp_path / "none.sock")]
    assert module.main() == 1
    out = capsys.readouterr().out
    assert "claude  STALE" in out and "restart_stack" in out and "codex   UNREACHABLE" in out
