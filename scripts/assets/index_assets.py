"""Index an extracted asset library: one JSON record per file plus a Markdown summary.

Usage: python scripts/assets/index_assets.py DEST [--ffprobe ffprobe]

Writes DEST/index.json (records: path, folder, kind, ext, bytes, seconds/width/height/fps/channels/rate, tags from the
file and folder names) and DEST/INDEX.md (counts and durations per folder and kind). _quarantine is never indexed.
Tags are inferred from names only, not reviewed by listening or looking.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

AUDIO = {".wav", ".mp3", ".aif", ".aiff", ".flac", ".ogg", ".m4a"}
VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"}
IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".bmp", ".heic", ".psd"}
FONT = {".ttf", ".otf", ".woff", ".woff2"}
STOP = {"the", "and", "of", "a", "an", "to", "in", "for", "with", "sfx", "fx", "sound", "sounds", "effect", "effects", "mp3", "wav",
        "final", "copy", "free", "download", "version", "v1", "v2", "hd", "4k", "1080p"}


def kind_of(ext: str) -> str:
    return "audio" if ext in AUDIO else "video" if ext in VIDEO else "image" if ext in IMAGE else "font" if ext in FONT else "other"


def tags(rel: Path) -> list[str]:
    words = re.split(r"[^a-z0-9]+", " ".join(rel.parts).lower().rsplit(".", 1)[0])
    return sorted({w for w in words if len(w) > 2 and w not in STOP and not w.isdigit()})


def probe(path: Path, ffprobe: str) -> dict:
    try:
        out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,r_frame_rate,channels,sample_rate",
                              "-of", "json", str(path)], capture_output=True, text=True, timeout=30).stdout
        data = json.loads(out or "{}")
    except (subprocess.TimeoutExpired, json.JSONDecodeError):
        return {"probe_error": True}
    info: dict = {}
    dur = (data.get("format") or {}).get("duration")
    if dur and dur != "N/A":
        info["seconds"] = round(float(dur), 2)
    for s in data.get("streams") or []:
        if s.get("codec_type") == "video" and s.get("width"):
            info.update(width=s["width"], height=s["height"])
            num, _, den = (s.get("r_frame_rate") or "0/1").partition("/")
            if den and float(den):
                info["fps"] = round(float(num) / float(den), 2)
        if s.get("codec_type") == "audio":
            info.update(channels=s.get("channels"), rate=int(s.get("sample_rate") or 0))
    return info


def main() -> int:
    dest = Path(sys.argv[1]).resolve()
    ffprobe = sys.argv[sys.argv.index("--ffprobe") + 1] if "--ffprobe" in sys.argv else "ffprobe"
    records = []
    for path in sorted(dest.rglob("*")):
        if not path.is_file() or path.name in ("index.json", "INDEX.md") or "_quarantine" in path.relative_to(dest).parts:
            continue
        rel = path.relative_to(dest)
        ext = path.suffix.lower()
        rec = {"path": str(rel), "folder": str(rel.parent), "kind": kind_of(ext), "ext": ext, "bytes": path.stat().st_size, "tags": tags(rel)}
        if rec["kind"] in ("audio", "video") or (rec["kind"] == "image" and ext != ".psd"):
            rec.update(probe(path, ffprobe))
        records.append(rec)
    (dest / "index.json").write_text(json.dumps({"root": str(dest), "count": len(records), "files": records}, indent=0), encoding="utf-8")
    by = defaultdict(lambda: {"files": 0, "bytes": 0, "seconds": 0.0})
    for r in records:
        top = Path(r["folder"]).parts[:2]
        key = ("/".join(top) or ".", r["kind"])
        by[key]["files"] += 1
        by[key]["bytes"] += r["bytes"]
        by[key]["seconds"] += r.get("seconds", 0.0) if r["kind"] in ("audio", "video") else 0.0
    lines = ["# Asset library index", "", f"{len(records)} files. Tags come from file and folder names and have not been reviewed.", "",
             "| Folder | Kind | Files | Size | Minutes |", "|---|---|---:|---:|---:|"]
    for (folder, kind), v in sorted(by.items()):
        lines.append(f"| {folder} | {kind} | {v['files']} | {v['bytes'] / 1e9:.2f} GB | {v['seconds'] / 60:.1f} |")
    (dest / "INDEX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(len(records), "files indexed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
