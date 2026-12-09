#!/usr/bin/env python3
"""Curated SFX catalogue from the imported asset pack (docs/assets-library.md, task T1).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/assets/build_curated_sfx.py [LIBRARY_DIR] [--per-family 12]

Reads LIBRARY_DIR/index.json (default data/assets-library/library), keeps only rights-clean files (assets/rights.py), picks takes for the 16 cue
families the long-form kit uses (rules below), measures peak and mean level with ffmpeg ``volumedetect`` (no models, no network) and writes
``data/assets-library/curated-sfx.json``: {family: [{path, seconds, peak_db, mean_db, gain_db}]}. ``gain_db`` brings each take's peak to -6 dBFS
so a seeded pick is level-matched; takes that start more than 0.15 s late, clip (peak above -0.1 dB) or are listed in data/assets-library/sfx-rejected.json are skipped; the mixer applies its own modest cue level on top. Re-running is deterministic.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from tubeforge.assets import rights  # noqa: E402

PACKS = ("All sfx/", "NEW SFX ALL/", "new one/SoundFX")
# family: (folder hints, word regex on the path, min s, max s)
FAMILIES: dict[str, tuple[tuple[str, ...], str, float, float]] = {
    "tap": (("Button", "Switch", "Construction"), r"tap|touch|press|knock|tick", 0.04, 0.8),
    "click": (("Button", "Keyboard & Mouse"), r"click", 0.04, 0.6),
    "tick": (("Switch", "Button", "Clock"), r"tick|switch", 0.04, 0.5),
    "key": (("Keyboard & Mouse",), r"key|type|typing", 0.04, 0.6),
    "whoosh": (("Whoosh", "Whooshes", "Cinematic"), r"whoosh|swish|swoosh", 0.3, 1.6),
    "rise": (("riser", "Riser", "Cinematic"), r"riser|rise|swell", 1.0, 4.0),
    "thud": (("Hits", "Percussion", "Cinematic"), r"thud|boom|impact|kick|hit", 0.3, 2.0),
    "alert": (("Notifications", "Alarm", "Chime"), r"alert|alarm|warning|attention", 0.2, 1.5),
    "error": (("Negative",), r"error|wrong|fail|buzz|denied|incorrect", 0.2, 1.5),
    "sms": (("Notifications",), r"message|notif|ping|sms|text", 0.2, 1.5),
    "tear": (("Paper",), r"tear|rip", 0.2, 2.0),
    "shred": (("Paper",), r"shred|crumple|rustle|page|flip|book|paper", 0.3, 2.5),
    "crack": (("Action Sound", "Construction", "Cinematic", "_Other", "Percussion", "SFX"), r"crack|snap|break|crunch|slam|bang|knock", 0.1, 1.5),
    "fizz": (("Sci-Fi", "Electric"), r"fizz|spark|zap|static|electric|sizzle", 0.2, 2.0),
    "soft": (("Notifications", "Positive", "Button", "Chime"), r".", 0.1, 0.7),
    "low": (("Cinematic", "Percussion"), r"low|rumble|drone|sub|deep", 0.5, 3.0),
}


def lead_silence(path: Path) -> float:
    """Seconds of near-silence (below -45 dB) at the start: a take that opens late makes the cue land behind the picture."""
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-t", "3", "-i", str(path), "-af", "silencedetect=n=-45dB:d=0.05", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=60)
    m = re.search(r"silence_start: (-?[\d.]+)[\s\S]*?silence_end: ([\d.]+)", done.stderr)
    return float(m.group(2)) if m and float(m.group(1)) <= 0.02 else 0.0


def levels(path: Path) -> tuple[float, float] | None:
    done = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-t", "6", "-i", str(path), "-af", "volumedetect", "-f", "null", "-"],
                          capture_output=True, text=True, timeout=60)
    peak = re.search(r"max_volume: (-?[\d.]+) dB", done.stderr)
    mean = re.search(r"mean_volume: (-?[\d.]+) dB", done.stderr)
    return (float(peak.group(1)), float(mean.group(1))) if peak and mean else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("library", nargs="?", type=Path, default=ROOT / "data/assets-library/library")
    ap.add_argument("--per-family", type=int, default=12)
    ap.add_argument("--out", type=Path, default=ROOT / "data/assets-library/curated-sfx.json")
    a = ap.parse_args()
    rejected = set()
    rej_file = a.out.parent / "sfx-rejected.json"
    if rej_file.is_file():
        rejected = set(json.loads(rej_file.read_text(encoding="utf-8")))  # takes the operator marked after listening
    files = [f for f in json.loads((a.library / "index.json").read_text())["files"]
             if f["kind"] == "audio" and f["path"].startswith(PACKS) and rights.verdict(f["path"]) == "ok" and f["path"] not in rejected]
    catalogue, used = {}, set()
    for family, (hints, words, lo, hi) in FAMILIES.items():
        pattern = re.compile(words, re.I)
        pool = [f for f in files if f["path"] not in used and lo <= (f.get("seconds") or 0) <= hi and pattern.search(f["path"])
                and any(h.lower() in f["folder"].lower() for h in hints)]
        pool.sort(key=lambda f: (f["folder"], f["path"]))
        step = max(1, len(pool) // (a.per_family * 2))
        picks = []
        for f in pool[::step]:
            lv = levels(a.library / f["path"])
            if lv and lv[0] > -30 and lv[0] <= -0.1 and lead_silence(a.library / f["path"]) <= 0.15:
                picks.append({"path": f["path"], "seconds": round(f["seconds"], 3), "peak_db": lv[0], "mean_db": lv[1], "gain_db": round(-6.0 - lv[0], 1)})
                used.add(f["path"])
            if len(picks) >= a.per_family:
                break
        catalogue[family] = picks
        print(f"{family:7s} {len(picks):2d} takes (pool {len(pool)})")
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps({"library": "data/assets-library/library", "licence": "operator-supplied, licence unverified",
                                 "credit": "Sound effects: operator-supplied library", "families": catalogue}, indent=1), encoding="utf-8")
    thin = [k for k, v in catalogue.items() if len(v) < 5]
    print("wrote", a.out, "| families under 5 takes:", thin or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
