#!/usr/bin/env python3
"""Make one Illustrated Cuts Short from a plan JSON (command line; the dashboard wiring is separate).

    PYTHONPATH=src python scripts/illustrated_make.py --plan plan.json --out out/dir --stills folder:/path/to/pngs \
        --audio-preset mahabharat-epic [--music file.mp3]

``--stills`` is ``folder:<dir>`` (files scene01.png, scene02.png, ... made by you or by Codex earlier), ``codex`` (runs ``codex exec`` once per
image, costs Codex usage, capped by ``--max-images``) or ``placeholder`` (dry run, never publishable). Nothing is published or approved.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--plan", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--stills", default="placeholder")
    ap.add_argument("--max-images", type=int, default=None)
    ap.add_argument("--audio-preset", default=None, help="id from config/audio-presets.json; omit for the plain spine mix")
    ap.add_argument("--music", type=Path, default=None, help="a music file; omitted = synthesized bed")
    ap.add_argument("--model", type=Path, default=Path("models/kokoro-v1.0.int8.onnx"))
    ap.add_argument("--voices", type=Path, default=Path("models/voices-v1.0.bin"))
    ap.add_argument("--width", type=int, default=1080)
    ap.add_argument("--height", type=int, default=1920)
    a = ap.parse_args()

    from tubeforge.docu import images
    from tubeforge.media import audio_presets, voice
    from tubeforge.pipeline import illustrated_short
    from tubeforge.rendering.illustrated.schema import IllustratedPlan

    plan = IllustratedPlan.model_validate(json.loads(a.plan.read_text(encoding="utf-8")))
    preset = audio_presets.get(a.audio_preset)
    tts = voice.kokoro_tts(a.model, a.voices, speed=preset.voice_speed or 1.0, lang="hi")
    if a.stills.startswith("folder:"):
        provider = images.FolderProvider(Path(a.stills.split(":", 1)[1]))
    elif a.stills == "codex":
        provider = images.CatalogedProvider(images.CodexImageProvider(max_images=a.max_images or len(plan.scenes)))
    else:
        provider = images.PlaceholderProvider()
    music = None
    if a.music:
        from tubeforge.pipeline.music import MusicSelection
        music = MusicSelection("synthesized")  # a library track needs a catalogue record; use the Studio picker for those
        print("note: --music files are not catalogue records; use the Studio music picker for licensed tracks", file=sys.stderr)
    out = illustrated_short.produce(plan, a.out, sources=[], tts=tts, image_provider=provider, audio_preset=a.audio_preset,
                                    max_images=a.max_images, music_selection=music, width=a.width, height=a.height)
    print(json.dumps(out.report, indent=2))
    print("final:", out.final)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
