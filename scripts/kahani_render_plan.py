#!/usr/bin/env python3
"""Render a kahani plan end to end on this machine: Kokoro Hindi voice, Whisper forced alignment, clear mix, HyperFrames, mux.

    PYTHONPATH=src NODE_PATH=<dir with esbuild, react, react-dom> HYPERFRAMES_BIN=<hyperframes> \
        python scripts/kahani_render_plan.py --plan tests/fixtures/scripts/kahani_good.json --out artifacts/review/kahani-t8 \
        [--fake-voice] [--no-align] [--stub-render]

No model API and no tokens: everything is local. Run through scripts/with_disk_tmp.sh; heavy (about 1.6 GB RAM at peak).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.pipeline import kahani_short  # noqa: E402
from tubeforge.rendering.kahani import alignment, hyperframes_renderer  # noqa: E402
from tubeforge.providers.voice import google_tts  # noqa: E402
from tubeforge.rendering.kahani.schema import KahaniPlan  # noqa: E402

SOURCES = [{"source_id": "s1", "url": "https://example.org/rani-lakshmibai", "title": "Rani Lakshmibai (reference retelling; replace with the real source)",
            "excerpt": "Rani Lakshmibai of Jhansi led the defence of her fort in 1858 during the uprising against the East India Company."}]


def fake_tts(text: str, voice: str):
    rate = 24000
    seconds = 0.33 * max(1, len(text.split()))
    t = np.arange(int(seconds * rate)) / rate
    return (0.25 * np.sin(2 * np.pi * 180 * t)).astype(np.float32), rate


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sources", type=Path, help="sources.json (source_id/url/title/excerpt); default: one placeholder")
    parser.add_argument("--voice-provider", choices=("auto", "kokoro", "google"), default="auto",
                        help="auto: Google only when Settings has it on and the key is set; google: Google first, Kokoro as the fallback; kokoro: local only")
    parser.add_argument("--fake-voice", action="store_true")
    parser.add_argument("--no-align", action="store_true", help="skip Whisper forced alignment (letter-weight estimate)")
    parser.add_argument("--stub-render", action="store_true", help="labelled boxes instead of HyperFrames")
    parser.add_argument("--kokoro-model", default=str(REPO / "models/kokoro-v1.0.int8.onnx"))
    parser.add_argument("--voices", default=str(REPO / "models/voices-v1.0.bin"))
    parser.add_argument("--hyperframes", default=os.environ.get("HYPERFRAMES_BIN", "hyperframes"))
    parser.add_argument("--node-path", default=os.environ.get("NODE_PATH", ""))
    args = parser.parse_args()
    plan = KahaniPlan.model_validate(json.loads(args.plan.read_text(encoding="utf-8")))
    tts = fake_tts if args.fake_voice else kahani_short.kokoro_hindi_tts(Path(args.kokoro_model), Path(args.voices))
    google = None
    if not args.fake_voice and args.voice_provider != "kokoro":
        client = google_tts.GoogleTtsClient(google_tts.default_root())
        if args.voice_provider == "google" or (google_tts.google_enabled() and client.key_is_set):
            google = google_tts.KahaniTts(client, google_tts.ConfigStore(google_tts.default_config_path()).load(), tts)
            tts = google
            print("voice: Google first, Kokoro as the fallback", flush=True)
    aligner = None
    if not args.no_align and not args.fake_voice:
        model, threads, _ = alignment.configured_options()
        aligner = alignment.WhisperLineAligner(model, threads=threads)
    if args.stub_render:
        renderer = kahani_short.stub_renderer
        width, height = 270, 480
    else:
        renderer = hyperframes_renderer.HyperFramesRenderer(hyperframes_bin=args.hyperframes, node_path=args.node_path, keep_project=args.out / "hf-project")
        width, height = 1080, 1920
    out = kahani_short.produce(plan, args.out, sources=json.loads(args.sources.read_text(encoding="utf-8")) if args.sources else SOURCES, tts=tts, renderer=renderer, aligner=aligner, width=width, height=height)
    if google is not None:                      # record provider, model, voice, terms and any fallback in the audio licence trail
        provenance = json.loads(out.audio_provenance.read_text(encoding="utf-8"))
        provenance["audio_licenses"] = [entry for entry in provenance["audio_licenses"] if entry.get("asset") != "voice"] + [google.license_entry()]
        out.audio_provenance.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
        out.report["voice"] = {"google_sentences": google.google_sentences, "fallback_sentences": google.fallback_sentences, "notes": google.notes}
    print(json.dumps(out.report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
