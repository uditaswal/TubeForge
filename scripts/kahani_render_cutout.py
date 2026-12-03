#!/usr/bin/env python3
"""Produce a Kahani Short with the cut-out renderer: shared voice, timing, mix and finish, picture from the cast library. Local, no model API.

    PYTHONPATH=src python scripts/kahani_render_cutout.py --package <content_package.json> --library data/art/cast-library --out <dir> [--reel-delivery] [--fake-voice --no-align]

Take the plan from a ``content_package.json`` (``kahani_plan`` and ``request.sources``). ``--reel-delivery`` applies the reel audio (tight timing, drone, closing boom)
for this run only; it does not change Settings.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.media import delivery, word_timing as alignment  # noqa: E402
from tubeforge.pipeline import kahani_short  # noqa: E402
from tubeforge.rendering.cutout.renderer import CutoutRenderer  # noqa: E402
from tubeforge.rendering.kahani.schema import KahaniPlan  # noqa: E402


def fake_tts(text: str, voice: str):
    rate = 24000
    t = np.arange(int(0.33 * max(1, len(text.split())) * rate)) / rate
    return (0.25 * np.sin(2 * np.pi * 180 * t)).astype(np.float32), rate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reel-delivery", action="store_true")
    parser.add_argument("--fake-voice", action="store_true")
    parser.add_argument("--no-align", action="store_true")
    parser.add_argument("--allow-qa-errors", action="store_true", help="record picture-check errors in the report but render anyway (never for a real Short)")
    parser.add_argument("--voice", choices=("hf_alpha", "hf_beta", "hm_omega", "hm_psi"), help="narrator for this run (default: the plan's own voice)")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--kokoro-model", default=str(REPO / "models/kokoro-v1.0.int8.onnx"))
    parser.add_argument("--voices", default=str(REPO / "models/voices-v1.0.bin"))
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    if args.voice:
        package["kahani_plan"]["voice"] = args.voice
    plan = KahaniPlan.model_validate(package["kahani_plan"])
    if args.reel_delivery:
        delivery.current = lambda: delivery.REEL
    tts = fake_tts if args.fake_voice else kahani_short.kokoro_hindi_tts(Path(args.kokoro_model), Path(args.voices))
    aligner = None
    if not args.no_align and not args.fake_voice:
        model, threads, _ = alignment.configured_options()
        aligner = alignment.WhisperLineAligner(model, threads=threads)
    renderer = CutoutRenderer(args.library, strict=not args.allow_qa_errors)
    started = time.monotonic()
    out = kahani_short.produce(plan, args.out, sources=package["request"]["sources"], tts=tts, renderer=renderer, aligner=aligner, width=args.width, height=args.height)
    out.report["cutout"] = {"elapsed_s": round(time.monotonic() - started), **renderer.last_report}
    print(json.dumps({k: out.report.get(k) for k in ("duration", "elapsed_s", "cutout")}, ensure_ascii=False, indent=1)[:1800])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
