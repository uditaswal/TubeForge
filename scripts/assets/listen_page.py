#!/usr/bin/env python3
"""Listening page for the curated SFX catalogue (docs/assets-library.md T1 acceptance): one player per take, grouped by cue family.

    python scripts/assets/listen_page.py            # writes data/assets-library/listen/index.html (+ symlink to the library)
    cd data/assets-library/listen && python3 -m http.server 8765 --bind 127.0.0.1   # then ssh -L 8765:127.0.0.1:8765 <host>

Nobody has listened to the catalogue yet: note takes to drop in `rejected` inside curated-sfx.json (the builder honours it on the next run).
"""
import html
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
base = ROOT / "data/assets-library"
data = json.loads((base / "curated-sfx.json").read_text(encoding="utf-8"))
out = base / "listen"
out.mkdir(exist_ok=True)
link = out / "library"
if not link.exists():
    os.symlink(os.path.relpath(base / "library", out), link)
rows = []
for family, takes in data["families"].items():
    rows.append(f"<h2>{html.escape(family)} <small>({len(takes)})</small></h2>")
    for t in takes:
        rows.append(f'<div><audio controls preload="none" src="library/{html.escape(t["path"], quote=True)}"></audio> '
                    f'<code>{html.escape(t["path"])}</code> {t["seconds"]}s peak {t["peak_db"]} dB</div>')
(out / "index.html").write_text("<!doctype html><meta charset=utf-8><title>Curated SFX</title><style>body{font:15px sans-serif;background:#0b0f14;color:#dde;max-width:1100px;margin:auto;padding:16px}div{margin:4px 0}code{color:#8bd}</style><h1>Curated SFX: listen and note rejects</h1>" + "\n".join(rows), encoding="utf-8")
print(out / "index.html")
