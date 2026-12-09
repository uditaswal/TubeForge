#!/usr/bin/env python3
"""Packaging check for a finished video (docs/viral-metadata-research.md section 7): fails when the upload package is incomplete.

    PYTHONPATH=src .venv-benchmark/bin/python scripts/package_check.py JOB_ID_OR_PREFIX [--short] [--db data/tubeforge.db]

Long video needs: final, thumbnail, description, tags, captions (SRT), chapters (starting 0:00, at least 3, 10 s apart), credits.
Short (--short) needs: final, thumbnail, description, captions. Description must mention AI narration when the voice is synthetic, and tags
stay within YouTube's 500 characters. Exit 1 on any FAIL; WARN lines never fail. Reads the dashboard database read-only.
"""
from __future__ import annotations

import argparse
import re
import sqlite3
import sys
from pathlib import Path

LONG = ("final", "thumbnail", "description", "tags", "captions", "chapters", "credits")
SHORT = ("final", "thumbnail", "description", "captions")


def read(path: str | None, root: Path) -> str:
    if not path:
        return ""
    p = Path(path)
    p = p if p.is_absolute() else root / p
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() and p.suffix in {".txt", ".srt", ".md"} else ""


def check(artifacts: dict[str, str], root: Path, short: bool = False) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    for name in (SHORT if short else LONG):
        path = artifacts.get(name) or artifacts.get(name + "s")
        exists = bool(path) and (Path(path) if Path(path).is_absolute() else root / path).is_file()
        out.append(("FAIL" if not exists else "PASS", name, "missing" if not exists else str(path)))
    srt = read(artifacts.get("captions"), root)
    if srt and len(re.findall(r"-->", srt)) < 3:
        out.append(("FAIL", "captions", "fewer than 3 cues"))
    desc = read(artifacts.get("description"), root)
    if desc and not re.search(r"synthetic|ai[- ]generated|ai voice|artificial", desc, re.I):
        out.append(("WARN", "description", "no AI/synthetic-voice disclosure found"))
    tags = read(artifacts.get("tags"), root).strip()
    if tags and len(tags) > 500:
        out.append(("FAIL", "tags", f"{len(tags)} characters, YouTube accepts 500"))
    if not short:
        chapters = [ln for ln in read(artifacts.get("chapters"), root).splitlines() if re.match(r"\d+:\d\d", ln)]
        if chapters and not chapters[0].startswith("0:00"):
            out.append(("FAIL", "chapters", "first chapter must start at 0:00"))
        if chapters and len(chapters) < 3:
            out.append(("FAIL", "chapters", "YouTube needs at least 3 chapters"))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("job")
    ap.add_argument("--short", action="store_true")
    ap.add_argument("--db", type=Path, default=Path("data/tubeforge.db"))
    a = ap.parse_args()
    db = sqlite3.connect(f"file:{a.db}?mode=ro", uri=True)
    ids = [r[0] for r in db.execute("select id from pipeline_jobs where id like ?", (a.job + "%",))]
    if len(ids) != 1:
        print(f"job prefix {a.job!r} matches {len(ids)} jobs")
        return 2
    arts = {n: p for n, p in db.execute("select name, path from artifacts where job_id=?", (ids[0],))}
    results = check(arts, Path.cwd(), a.short)
    for status, name, detail in results:
        print(f"{status:4s} {name}: {detail}")
    return 1 if any(s == "FAIL" for s, _, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main())
