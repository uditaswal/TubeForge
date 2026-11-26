"""Allowance display: only what the runner reports, labelled estimates, no invented reset time (fake ledger responses)."""
import json

from tubeforge.pipeline.clip_budget import allowance, estimate_text
from tubeforge.providers.content.host_runner_protocol import HostRunnerResponse, HostRunnerSuccess


def reply(package):
    success = HostRunnerSuccess(package=package, provenance={})
    return HostRunnerResponse(ok=True, result=success).model_dump_json().encode()


def test_known_allowance_passes_through_only_reported_numbers(tmp_path):
    socket = tmp_path / "runner.sock"
    socket.write_text("")
    seen = allowance(socket, call=lambda *a: reply({"capability": "clip-budget-v1", "available_calls": 7, "remaining_usd": 4.2, "can_start": True, "secret": "x"}))
    assert seen == {"state": "known", "source": "the host runner's ledger (read-only)", "available_calls": 7, "remaining_usd": 4.2, "can_start": True}
    assert "next_release_at" not in seen                                          # no reset time unless the ledger reported one


def test_runner_down_too_old_or_silent_is_unavailable_with_the_reason(tmp_path):
    assert allowance(tmp_path / "missing.sock")["reason"].startswith("the Claude runner is not running")
    socket = tmp_path / "r.sock"
    socket.write_text("")
    assert "too old" in allowance(socket, call=lambda *a: reply({"capability": "other"}))["reason"]
    def broken(*a):
        raise OSError("refused")
    assert "did not answer" in allowance(socket, call=broken)["reason"]
    assert "did not answer" in allowance(socket, call=lambda *a: b"not json")["reason"]


def test_estimate_is_labelled_and_says_what_it_leaves_out():
    forecast = {"basis": "duration-only-v1", "planned_calls": 6, "window_calls_without_packing": 5, "possible_rerank_calls": 1}
    shown = estimate_text(forecast)
    assert shown["state"] == "estimate" and shown["planned_calls"] == 6 and "cached windows" in shown["note"] and "language calls" in shown["note"]
    assert estimate_text({"planned_calls": None})["state"] == "unavailable" and estimate_text(None)["state"] == "unavailable"
