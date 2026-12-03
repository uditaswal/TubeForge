#!/usr/bin/env python3
"""A/B of word stress: the same story, voice, drone, cues and mastering twice, with and without the stress step. Local, no model API, no picture render.

    PYTHONPATH=src python scripts/emphasis_demo.py --package <content_package.json> --voice hf_beta --out <dir>

Writes <dir>/plain.m4a, <dir>/stressed.m4a and <dir>/emphasis-report.json (every stressed word with its measured pitch and level before and after).
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.media import delivery, emphasis, word_timing as alignment  # noqa: E402
from tubeforge.pipeline import kahani_short  # noqa: E402
from tubeforge.rendering.kahani.schema import KahaniPlan  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--voice", choices=("hf_alpha", "hf_beta", "hm_omega", "hm_psi"), default="hf_beta")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--kokoro-model", default=str(REPO / "models/kokoro-v1.0.int8.onnx"))
    parser.add_argument("--voices", default=str(REPO / "models/voices-v1.0.bin"))
    args = parser.parse_args()
    package = json.loads(args.package.read_text(encoding="utf-8"))
    package["kahani_plan"]["voice"] = args.voice
    plan = KahaniPlan.model_validate(package["kahani_plan"])
    delivery.current = lambda: delivery.REEL
    tts = kahani_short.kokoro_hindi_tts(Path(args.kokoro_model), Path(args.voices))
    model, threads, _ = alignment.configured_options()
    real_pick = emphasis.pick_targets
    report: dict = {"voice": args.voice}
    for name, stressed in (("plain", False), ("stressed", True)):
        emphasis.pick_targets = real_pick if stressed else (lambda *a, **k: [])
        folder = args.out / name
        out = kahani_short.produce(plan, folder, sources=package["request"]["sources"], tts=tts, renderer=kahani_short.stub_renderer,
                                   aligner=alignment.WhisperLineAligner(model, threads=threads), width=270, height=480, audio_delivery="reel")
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(out.final), "-vn", "-c:a", "copy", str(args.out / f"{name}.m4a")], check=True)
        provenance = json.loads(out.audio_provenance.read_text())
        report[name] = {"lufs": out.report["lufs"], "true_peak_db": out.report["true_peak_db"], "duration_s": out.report["duration_s"]}
        if stressed:
            report["words"] = [{k: w[k] for k in ("word", "kind", "start", "semitones", "gain_db", "before", "after", "effect")} for w in provenance.get("emphasis", {}).get("words", [])]
    (args.out / "emphasis-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    effects = [w["effect"] for w in report.get("words", [])]
    semis = [e["semitones"] for e in effects if e["semitones"] is not None]
    print(json.dumps({"voice": args.voice, "stressed_words": len(effects), "median_semitones": sorted(semis)[len(semis) // 2] if semis else None,
                      "median_db": sorted(e["db"] for e in effects if e["db"] is not None)[len(effects) // 2] if effects else None,
                      "plain": report["plain"], "stressed": report["stressed"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
