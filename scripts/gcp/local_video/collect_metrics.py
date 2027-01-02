#!/usr/bin/env python3
"""Numbers for the report: Claude tokens (from the session transcript), Codex and Gemini TTS tokens, render times, GPU energy.

usage: collect_metrics.py data/hosted/gcp_test TRANSCRIPT.jsonl   -> writes data/hosted/gcp_test/metrics.json
"""
import collections
import json
import re
import statistics
import sys
from datetime import datetime
from pathlib import Path


def claude(transcript: Path) -> dict:
    files = [transcript, *sorted((transcript.with_suffix("") / "subagents").glob("*.jsonl"))]
    out = {}
    for path in files:
        seen, rates, previous = {}, {}, None
        for raw in path.read_text().splitlines():
            entry = json.loads(raw)
            stamp = entry.get("timestamp")
            message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
            usage = message.get("usage")
            if usage:
                seen[message["id"]] = (message.get("model"), usage)
                if previous and stamp:
                    gap = (datetime.fromisoformat(stamp.replace("Z", "+00:00")) - datetime.fromisoformat(previous.replace("Z", "+00:00"))).total_seconds()
                    if 2 <= gap <= 300 and (usage.get("output_tokens") or 0) > 300:
                        rates[message["id"]] = usage["output_tokens"] / gap
            elif stamp:
                previous = stamp
        for model, usage in seen.values():
            total = out.setdefault(model, collections.Counter())
            total["requests"] += 1
            for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
                total[key] += usage.get(key) or 0
        if path == transcript and rates:
            out["approx_output_tokens_per_s"] = round(statistics.median(rates.values()), 1)
    return out


def main() -> None:
    root, transcript = Path(sys.argv[1]), Path(sys.argv[2])
    data: dict = {"claude": claude(transcript)}
    codex = {}
    for log in sorted((root / "stills").glob("*.codex.log")):
        found = re.search(r"tokens used\s*\n([\d,]+)", log.read_text(errors="replace"))
        if found:
            codex[log.name.split(".")[0]] = int(found.group(1).replace(",", ""))
    data["codex_still_tokens"] = codex
    rows = [json.loads(line) for path in (root / "audio").rglob("usage.jsonl") for line in path.read_text().splitlines()]
    data["gemini_tts"] = {"takes": len(rows), "input_tokens": sum(r["input_tokens"] for r in rows),
                          "output_tokens": sum(r["output_tokens"] for r in rows), "wall_s": round(sum(r["wall_s"] for r in rows), 1),
                          "audio_s": round(sum(r["audio_s"] for r in rows), 1)}
    timing = root / "local" / "timing.jsonl"
    data["renders"] = [json.loads(line) for line in timing.read_text().splitlines()] if timing.is_file() else []
    power = root / "local" / "power.csv"
    if power.is_file():
        watts = []
        for line in power.read_text().splitlines()[1:]:
            parts = line.split(",")
            if len(parts) == 4 and float(parts[2]) > 50:
                watts.append(float(parts[1]))
        if watts:
            data["gpu_power"] = {"busy_samples": len(watts), "mean_watts_busy": round(statistics.mean(watts), 1), "max_watts": max(watts)}
    (root / "metrics.json").write_text(json.dumps(data, indent=1))
    print(json.dumps({k: v for k, v in data.items() if k != "renders"}, indent=1))
    totals = collections.Counter()
    for row in data["renders"]:
        totals[row["model"]] += row["seconds_wall"]
    print("render seconds by model", dict(totals), "renders", len(data["renders"]))


if __name__ == "__main__":
    main()
