"""Durable per-window work for opt-in provisional previews; no application imports."""
from __future__ import annotations

import asyncio
import copy
import hashlib
import json
import time
from typing import Awaitable, Callable

from .cancellation import TaskCancelled

CONTRACT = "progressive-clips-v1"


def identity(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False, allow_nan=False).encode()).hexdigest()


class UnresolvedAnalysis(RuntimeError):
    """An earlier dispatch has no reusable result; a resume must not pay again."""


class ProgressiveAnalysis:
    def __init__(self, saved: dict | None, *, save: Callable[[dict], Awaitable[None]],
                 on_window=None, should_cancel=None, source_identity: str):
        self.state = copy.deepcopy(saved) if saved else {
            "contract": CONTRACT, "started_at": time.time(), "calls": {},
        }
        self.save, self.on_window, self.should_cancel = save, on_window, should_cancel
        self.source_identity = source_identity
        self.lock = asyncio.Lock()

    async def check_cancelled(self):
        if self.should_cancel and await self.should_cancel():
            raise TaskCancelled()

    async def bind(self, windows: list[dict], runtime: dict):
        binding = identity({"source": self.source_identity, "windows": windows, "runtime": runtime})
        if self.state.get("contract") != CONTRACT:
            raise UnresolvedAnalysis("The saved progressive-analysis contract changed; inspect it before dispatch")
        if self.state.get("binding") not in (None, binding):
            raise UnresolvedAnalysis("Saved analysis belongs to different source, prompts or runtime resources")
        self.state.update(binding=binding, windows=copy.deepcopy(windows))
        await self.save(copy.deepcopy(self.state))
        # Check every unknown outcome before admitting even an unrelated new window.
        for key, record in self.state["calls"].items():
            if record.get("state") in {"unresolved", "failed"}:
                raise UnresolvedAnalysis(f"Analysis dispatch {key} is unresolved or failed; no automatic paid replay")

    def completed(self, key: str) -> bool:
        record = self.state["calls"].get(key, {})
        if record.get("state") != "complete":
            return False
        if identity(record.get("result")) != record.get("result_sha256"):
            raise UnresolvedAnalysis("Saved window result failed its integrity check; no automatic paid replay")
        return True

    def remaining_calls(self, *, rerank: bool) -> int:
        windows = sum(not self.completed(w["id"]) for w in self.state["windows"])
        # Once all windows are cached, count the exact ranking need after local
        # validation. Zero/one surviving candidate requires no model admission.
        return windows + int(windows > 0 and rerank and not self.completed("rerank"))

    async def remember_local(self, key: str, result):
        async with self.lock:
            prior = copy.deepcopy(self.state["calls"].get(key))
            if prior and prior.get("state") not in {"complete", "not_started"}:
                raise UnresolvedAnalysis("An unresolved dispatch cannot be replaced by a local result")
            self.state["calls"][key] = {"state": "complete", "result": copy.deepcopy(result),
                                         "result_sha256": identity(result), "local": True}
            try:
                await self.save(copy.deepcopy(self.state))
            except BaseException:
                if prior is None:
                    self.state["calls"].pop(key, None)
                else:
                    self.state["calls"][key] = prior
                raise

    def status(self) -> dict:
        windows = self.state.get("windows", [])
        finished = [w for w in windows if self.completed(w["id"])]
        return {"contract": CONTRACT, "provisional": True,
                "completed_windows": len(finished), "total_windows": len(windows),
                "completed_window_ranges": [w["bounds"] for w in finished],
                "transcript_coverage": [span for w in finished for span in w.get("coverage", [])],
                "analysis_complete": len(finished) == len(windows) and bool(windows),
                "ranking_complete": bool(windows) and len(finished) == len(windows)
                                    and (len(windows) == 1 or self.completed("rerank")),
                "started_at": self.state["started_at"]}

    async def invoke(self, key: str, call, *, preflight=None, is_prelaunch_refusal=None):
        await self.check_cancelled()
        async with self.lock:
            if self.completed(key):
                return copy.deepcopy(self.state["calls"][key]["result"])
            prior = self.state["calls"].get(key, {})
            if prior.get("state") not in (None, "not_started"):
                raise UnresolvedAnalysis(f"Analysis dispatch {key} has no accepted result; no automatic paid replay")
            if preflight:
                await preflight()
            self.state["calls"][key] = {"state": "unresolved", "admitted_at": time.time()}
            await self.save(copy.deepcopy(self.state))  # Commit before any model dispatch.
        try:
            result = await call()
        except Exception as error:
            async with self.lock:
                refused = bool(is_prelaunch_refusal and is_prelaunch_refusal(error))
                self.state["calls"][key].update(state="not_started" if refused else "failed",
                                                 error_type=type(error).__name__)
                await self.save(copy.deepcopy(self.state))
            raise
        # BaseException/process death leaves the already-committed unresolved claim.
        async with self.lock:
            prior = copy.deepcopy(self.state["calls"][key])
            self.state["calls"][key].update(state="complete", result=copy.deepcopy(result),
                                             result_sha256=identity(result), finished_at=time.time())
            try:
                await self.save(copy.deepcopy(self.state))  # Paid work is safe before preview work begins.
            except BaseException:
                self.state["calls"][key] = prior
                raise
        return result

    async def notify_window(self, key: str, result: dict):
        await self.check_cancelled()
        if self.on_window:
            await self.on_window(key, result, self.status())
