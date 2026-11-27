from __future__ import annotations

import json
import socket

from tubeforge import host_codex_runner


def test_a_client_that_hangs_up_before_the_error_reply_does_not_stop_the_runner(monkeypatch) -> None:
    # Reproduces the 27 Nov crash: the request failed, the error reply then hit a socket the worker had already
    # closed (BrokenPipeError), and the uncaught error ended the whole socket-activated runner service.
    server_side, client_side = socket.socketpair()
    client_side.close()
    monkeypatch.setattr(host_codex_runner, "receive_request", lambda connection: (_ for _ in ()).throw(ValueError("boom")))
    host_codex_runner.serve_connection(server_side)  # must return normally


def test_an_empty_connection_is_tolerated() -> None:
    server_side, client_side = socket.socketpair()
    client_side.close()
    host_codex_runner.serve_connection(server_side)


def test_the_next_client_is_still_answered_after_a_hang_up(monkeypatch) -> None:
    monkeypatch.setattr(host_codex_runner, "receive_request", lambda connection: (_ for _ in ()).throw(ValueError("boom")))
    gone, gone_client = socket.socketpair()
    gone_client.close()
    host_codex_runner.serve_connection(gone)
    alive, alive_client = socket.socketpair()
    host_codex_runner.serve_connection(alive)
    reply = json.loads(alive_client.recv(65_536))
    alive_client.close()
    assert reply["ok"] is False and reply["failure"]["code"] == "invalid_output"
