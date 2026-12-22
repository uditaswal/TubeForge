#!/usr/bin/env python3
"""Plan and (with --yes --max-clips N) generate Vertex AI Veo 3.1 hero clips for an episode.

Reads ``<episode>/veo_prompts.json``, caches every generated MP4 by content hash in ``data/cache/veo/``,
copies into ``<episode>/clips/<canonical_name>.mp4``, updates ``episode.json`` ``video_clip``, and
catalogues each clip in the Media Library (``media_type="video"``) so it is never regenerated.

Usage:
    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.make_veo_clips data/series/mahabharata/ep11
    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.make_veo_clips data/series/mahabharata/ep11 --yes --max-clips 2
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
from pathlib import Path

from tubeforge.assets.image_catalog import ImageCatalog, canonical_asset_name
from tubeforge.providers.media.vertex_veo import DEFAULT_MODEL, MODEL_ENV, VeoRequest, VertexVeoClient, veo_cache_key


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("episode", type=Path)
    parser.add_argument("--yes", action="store_true", help="actually call Vertex AI Veo for uncached clips")
    parser.add_argument("--max-clips", type=int, default=0, help="maximum uncached Veo clips to bill")
    parser.add_argument("--model", default=os.environ.get(MODEL_ENV) or DEFAULT_MODEL)
    args = parser.parse_args(argv)

    ep_dir = args.episode
    prompts_file = ep_dir / "veo_prompts.json"
    spec_file = ep_dir / "episode.json"
    if not prompts_file.is_file() or not spec_file.is_file():
        raise SystemExit(f"Need both {prompts_file} and {spec_file}")

    cfg = json.loads(prompts_file.read_text(encoding="utf-8"))
    spec = json.loads(spec_file.read_text(encoding="utf-8"))
    series = str(cfg.get("series") or spec.get("series") or "series")
    ep_num = int(cfg.get("episode") or spec.get("episode") or 1)
    client = VertexVeoClient()
    catalog = ImageCatalog()

    ep_root = ep_dir.resolve()
    valid_still_ids = {s["id"] for s in spec.get("stills", []) if isinstance(s, dict) and "id" in s}

    plan = []
    for item in cfg.get("hero_clips", []):
        sid = str(item.get("still_id") or "")
        if sid not in valid_still_ids:
            raise SystemExit(f"Invalid still_id {sid!r} in {prompts_file}: not found in episode.json stills.")
        raw_img = item.get("start_image")
        if raw_img:
            cand = Path(raw_img)
            if cand.is_absolute():
                # Only permit absolute paths that still resolve strictly inside ep_dir.
                start_img = cand
            else:
                # Try relative to ep_dir first, then fallback to ep_dir/stills/<sid>.png.
                start_img = (ep_dir / cand) if (ep_dir / cand).exists() else (ep_dir / "stills" / f"{sid}.png")
        else:
            start_img = ep_dir / "stills" / f"{sid}.png"
        resolved_img = start_img.resolve()
        if not resolved_img.is_relative_to(ep_root):
            raise SystemExit(f"Refusing start_image outside episode directory {ep_root}: {start_img}")
        if not resolved_img.is_file():
            raise SystemExit(f"Missing start_image for {sid}: {resolved_img}")
        out_name = canonical_asset_name(series, ep_num, sid, item.get("priority", sid), ".mp4")
        out_path = ep_dir / "clips" / out_name
        req = VeoRequest(
            image_path=resolved_img,
            prompt=item["prompt"],
            duration_seconds=int(item.get("duration_seconds", cfg.get("duration_seconds", 8))),
            aspect_ratio=str(item.get("aspect_ratio", cfg.get("aspect_ratio", "9:16"))),
            resolution=str(item.get("resolution", cfg.get("resolution", "720p"))),
            generate_audio=bool(item.get("generate_audio", cfg.get("generate_audio", False))),
            model=args.model,
        )
        key = veo_cache_key(req)
        if out_path.is_file():
            state = "exists"
        elif (client.clips_dir / f"{key}.mp4").is_file():
            state = "cache-hit"
        else:
            state = "generate"
        plan.append((sid, req, out_path, state))
        print(f"{sid}: {state} -> {out_path.name} ({req.duration_seconds}s {req.resolution} {req.model})")

    to_bill = sum(1 for *_, st in plan if st == "generate")
    print(f"Summary: exists={sum(st == 'exists' for *_, st in plan)}, cache-hit={sum(st == 'cache-hit' for *_, st in plan)}, generate={to_bill}")
    if not args.yes:
        return 0
    if to_bill > args.max_clips:
        raise SystemExit(f"Refusing: {to_bill} uncached clips exceed --max-clips {args.max_clips}.")

    (ep_dir / "clips").mkdir(parents=True, exist_ok=True)
    updated = False
    by_id = {s["id"]: s for s in spec.get("stills", [])}
    for sid, req, out_path, state in plan:
        if state != "exists":
            res = client.generate(req)
            shutil.copy2(res.mp4_path, out_path)
            catalog.add(out_path, {
                "source": "ai", "provider": "vertex-veo", "model": req.model, "prompt": req.prompt,
                "topic": series, "tags": [f"series:{series}", f"ep{ep_num:02d}", f"scene:{sid}", req.model, "hero-clip"],
                "used_by": [f"{series}-ep{ep_num:02d}"], "original_name": out_path.name,
            })
        if sid in by_id:
            rel = f"clips/{out_path.name}"
            if by_id[sid].get("video_clip") != rel:
                by_id[sid]["video_clip"] = rel
                updated = True
    if updated:
        spec_file.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"Updated video_clip paths in {spec_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
