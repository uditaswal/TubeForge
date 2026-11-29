"""What the clip allowance really is, for display: a read-only look at the host runner's ledger, never a guess.

``allowance`` asks the runner (the read-only ``InspectClipBudgetV1`` operation: no model is launched and nothing is spent)
and returns only the numbers it reported. A local Setting is a limit the operator chose, not what remains, so it is shown
separately. ``estimate_text`` states what an estimate includes and excludes. No reset time is invented: one is shown only
if the ledger reported it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

KNOWN = ("available_calls", "remaining_usd", "can_start", "clip_calls_used", "clip_calls_limit", "shared_calls_used", "shared_calls_limit", "next_release_at")


def allowance(socket_path: Path, *, timeout: float = 5.0, call: Callable[..., bytes] | None = None) -> dict[str, Any]:
    from tubeforge.providers.content import clip_runner
    from tubeforge.providers.content.host_runner_protocol import HostRunnerResponse, InspectClipBudgetRequest
    if not Path(socket_path).exists():
        return {"state": "unavailable", "reason": "the Claude runner is not running, so the remaining allowance cannot be read"}
    try:
        raw = (call or clip_runner._request)(str(socket_path), InspectClipBudgetRequest(planned_calls=1).model_dump_json().encode(), timeout)
        response = HostRunnerResponse.model_validate_json(raw)
    except (OSError, ValueError):
        return {"state": "unavailable", "reason": "the runner did not answer the allowance question; check that it is running"}
    if not response.ok or response.result is None or response.result.package.get("capability") != "clip-budget-v1":
        return {"state": "unavailable", "reason": "the running host runner is too old to report the allowance; install the matching runner and restart it"}
    package = response.result.package
    return {"state": "known", "source": "the host runner's ledger (read-only)", **{key: package[key] for key in KNOWN if key in package}}


def estimate_text(forecast: dict[str, Any] | None) -> dict[str, Any]:
    """The saved early forecast, labelled as an estimate with what it leaves out."""
    if not forecast or forecast.get("planned_calls") is None:
        return {"state": "unavailable", "reason": "the length of the source is not known yet"}
    return {"state": "estimate", "planned_calls": forecast["planned_calls"], "window_calls": forecast.get("window_calls_without_packing"), "rerank_calls": forecast.get("possible_rerank_calls"),
            "note": "An estimate from the source length. It does not include cached windows, retries or optional language calls, and the real count can be lower after windows are packed."}
