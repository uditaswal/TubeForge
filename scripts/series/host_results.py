"""Copy finished episodes into data/proofs/series/<series>/ and write one review page, data/hosted/series-<series>.html.

    PYTHONPATH=src python -m scripts.series.host_results mahabharata [--index]

The review server (loopback port 62070, started from data/hosted) already serves data/hosted/proofs -> data/proofs, so the page is at
http://127.0.0.1:62070/series-<series>.html. `--index` also adds a link near the top of data/hosted/index.html. Only copies; never deletes.
"""
from __future__ import annotations

import argparse
import html
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("series")
    ap.add_argument("--index", action="store_true")
    a = ap.parse_args(argv)
    src = ROOT / "data/series" / a.series
    dest = ROOT / "data/proofs/series" / a.series
    dest.mkdir(parents=True, exist_ok=True)
    cards = []
    for ep in sorted(src.glob("ep??")):
        spec = json.loads((ep / "episode.json").read_text(encoding="utf-8"))
        n = spec["episode"]
        final = ep / "final.mp4"
        if not final.is_file():
            cards.append(f'<div class=c><p>Episode {n}: {html.escape(spec["title"])}</p><p>not finished yet</p></div>')
            continue
        shutil.copy2(final, dest / f"ep{n:02d}.mp4")
        for name in ("thumb_1080x1920.jpg", "thumb_1280x720.jpg"):
            if (ep / name).is_file():
                shutil.copy2(ep / name, dest / f"ep{n:02d}_{name}")
        qa = ep / "qa/report.json"
        status = "no QA report"
        if qa.is_file():
            gates = json.loads(qa.read_text()).get("gates", {})
            bad = [k for k, v in gates.items() if v.get("status") != "PASS"]
            status = "QA: all gates pass" if not bad else "QA failing: " + ", ".join(bad)
        base = f"proofs/series/{a.series}/ep{n:02d}"
        cards.append(
            f'<div class=c><p><b>Episode {n}</b> {html.escape(spec["title"])}</p>'
            f'<video controls preload="none" playsinline poster="{base}_thumb_1080x1920.jpg" src="{base}.mp4"></video>'
            f'<p><a href="{base}_thumb_1280x720.jpg">thumbnail 16:9</a> · <a href="{base}_thumb_1080x1920.jpg">thumbnail 9:16</a> · {html.escape(status)}</p>'
            f'<p class=s>Source: {html.escape(spec.get("source", ""))}</p></div>')
    page = ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            f"<title>{a.series} series</title><style>body{{background:#0b1020;color:#e8ecf7;font:15px system-ui;max-width:1200px;margin:auto;padding:16px}}"
            "video{width:100%;max-width:360px;border-radius:10px;background:#000}.c{display:inline-block;margin:0 14px 18px 0;vertical-align:top;width:360px;max-width:100%}"
            "a{color:#7aa2ff}.s{font-size:12px;color:#9aa6c5}</style>"
            f"<h1>{a.series}: episodes</h1><p>Unpublished review copies. Nothing here was uploaded.</p>" + "".join(cards))
    out = ROOT / f"data/hosted/series-{a.series}.html"
    out.write_text(page, encoding="utf-8")
    print(f"wrote {out}")
    if a.index:
        index = ROOT / "data/hosted/index.html"
        text = index.read_text(encoding="utf-8")
        link = f'<p><a href="series-{a.series}.html"><b>{a.series} series: all episodes</b></a></p>'
        if link not in text:
            i = text.find("<h2>")
            index.write_text(text[:i] + link + text[i:], encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
