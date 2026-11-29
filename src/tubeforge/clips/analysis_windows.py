"""Shared time-window rules and an advisory forecast before source acquisition."""
from __future__ import annotations

import math

ANALYSIS_WINDOW_SECONDS = 12 * 60
ANALYSIS_WINDOW_OVERLAP_SECONDS = 2 * 60
ANALYSIS_SINGLE_WINDOW_MAX_SECONDS = 15 * 60


def window_bounds(total_seconds, window_seconds=ANALYSIS_WINDOW_SECONDS,
                  overlap_seconds=ANALYSIS_WINDOW_OVERLAP_SECONDS,
                  single_window_max_seconds=ANALYSIS_SINGLE_WINDOW_MAX_SECONDS):
    if total_seconds <= single_window_max_seconds:
        return [[0, total_seconds]]
    step = max(1, window_seconds - overlap_seconds)
    bounds = []
    start = 0
    while True:
        end = start + window_seconds
        if end >= total_seconds:
            bounds.append([start, total_seconds])
            break
        bounds.append([start, end])
        start += step
    if len(bounds) > 1 and bounds[-1][1] - bounds[-1][0] < window_seconds // 2:
        bounds.pop()
        bounds[-1][1] = total_seconds
    return bounds


def duration_forecast(duration_seconds, source_window=None):
    """Assume continuous speech; packing, actual coverage and retries are unknown."""
    if source_window is not None:
        start, end = map(float, source_window)
    elif duration_seconds is not None:
        start, end = 0.0, float(duration_seconds)
    else:
        return {"basis": "duration-unavailable", "planned_calls": None, "allowance_checked": False}
    if not math.isfinite(start) or not math.isfinite(end) or start < 0 or end <= start:
        raise ValueError("source range for call forecast is invalid")
    # Timed transcripts use source timestamps, so count only intersecting windows.
    windows = sum(a < end and b > start for a, b in window_bounds(math.ceil(end)))
    rerank = int(windows > 1)
    return {"basis": "duration-only-v1", "source_range": [start, end],
            "window_calls_without_packing": windows, "possible_rerank_calls": rerank,
            "planned_calls": windows + rerank, "allowance_checked": False,
            "excludes": ["sparse-window-packing", "retries", "optional-later-ai-stages"]}
