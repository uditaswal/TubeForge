"""Worker-side transport that lets the clip engine ask the host Claude runner for completions."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Callable, Optional

from tubeforge.clips.runner_model import RunnerError, RunnerBudgetError
from tubeforge.providers.content.host_runner import _request
from tubeforge.providers.content.host_runner_protocol import CLIP_PROMPT_MAX_CHARS, ClipCompletionRequest, InspectClipBudgetRequest, HostRunnerResponse

Call = Callable[[str, bytes, int], bytes]


class ClipRunnerTransport:
    """``(system, prompt, schema) -> answer text`` over the runner's Unix socket."""

    def __init__(self, socket_path: Path, *, timeout_seconds: int = 600, call: Call = _request) -> None:
        self.socket_path, self.timeout_seconds, self._call = Path(socket_path), timeout_seconds, call

    async def __call__(self, system: str, prompt: str, schema: Optional[dict]) -> str:
        if len(prompt) > CLIP_PROMPT_MAX_CHARS:
            raise RunnerError(f"The clip prompt is {len(prompt):,} characters; the runner accepts at most {CLIP_PROMPT_MAX_CHARS:,}.")
        request = ClipCompletionRequest(system=system[:20_000], prompt=prompt, output_schema=schema)
        try:
            raw = await asyncio.to_thread(self._call, str(self.socket_path), request.model_dump_json().encode(), self.timeout_seconds)
            response = HostRunnerResponse.model_validate_json(raw)
        except OSError as error:
            raise RunnerError(f"The Claude runner is not reachable: {type(error).__name__}") from error
        if not response.ok or response.result is None:
            failure = response.failure
            error = RunnerBudgetError if failure and failure.code in {'quota_exhausted','allowance_exhausted'} else RunnerError
            raise error(f"The Claude runner refused the clip request ({failure.code if failure else 'unknown'}): {failure.message if failure else ''}"[:600])
        return json.dumps(response.result.package)

    async def budget_status(self, planned_calls: int = 1) -> dict:
        request = InspectClipBudgetRequest(planned_calls=planned_calls)
        try:
            raw = await asyncio.to_thread(self._call, str(self.socket_path), request.model_dump_json().encode(), self.timeout_seconds)
            response = HostRunnerResponse.model_validate_json(raw)
        except (OSError, ValueError) as error:
            raise RunnerError('Clip allowance inspection is unavailable; check the host runner connection and matching version.') from error
        if not response.ok or response.result is None or response.result.package.get('capability') != 'clip-budget-v1':
            raise RunnerError('The host runner does not support clip allowance inspection; install the matching runner and restart it before analysis.')
        return response.result.package

    @staticmethod
    def require_budget(status: dict, planned_calls: int) -> None:
        if status.get('can_start') is not True:
            raise RunnerBudgetError(
                f"Clip processing plans {planned_calls} calls; {status.get('available_calls', 0)} remain "
                f"across the clip and shared limits, with ${float(status.get('remaining_usd', 0)):.2f} remaining. "
                'No new AI call started. Wait for the rolling allowance or change the Clips limit in Settings; shared limits still apply.'
            )

    async def inspect_budget(self, planned_calls: int) -> dict:
        status = await self.budget_status(planned_calls)
        self.require_budget(status, planned_calls)
        return status

    def ping(self) -> bool:
        """True when something answers on the socket (used by the Clips page status strip)."""
        try:
            return Path(self.socket_path).exists()
        except OSError:
            return False
