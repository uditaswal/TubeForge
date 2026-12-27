#!/usr/bin/env python3
"""Make a 10-minute illustrated documentary. Subcommands (each is cheap unless noted):

  prompt     write the writer prompt + JSON schema for a topic        (no model call)
  plan       ask Codex CLI for the plan                                (ONE Codex call; needs the operator's go-ahead)
  check      validate a plan and print its estimated length            (no call)
  images     write the image checklist; --provider codex|codex-sheet|folder|placeholder   (codex: one call per image; codex-sheet: one call per 4 images, --max-images counts calls)
  render     voice + timing + shots + captions + mix -> final.mp4      (local; heavy: run in the background, one at a time)

    PYTHONPATH=src .venv-benchmark/bin/python scripts/docu_make.py prompt --topic "..." --out runs/x
Run through scripts/with_disk_tmp.sh.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.docu import images, schema, script_prompt, storyboard  # noqa: E402


def load_plan(path: Path) -> schema.DocuPlan:
    return schema.DocuPlan.model_validate_json(path.read_text(encoding="utf-8"))


def cmd_prompt(args) -> int:
    notes = args.notes.read_text(encoding="utf-8") if args.notes else ""
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "writer-prompt.txt").write_text(script_prompt.build_prompt(args.topic, minutes=args.minutes, source_notes=notes), encoding="utf-8")
    (args.out / "plan.schema.json").write_text(json.dumps(script_prompt.output_schema(), indent=2), encoding="utf-8")
    print(f"wrote {args.out}/writer-prompt.txt and plan.schema.json")
    return 0


def cmd_plan(args) -> int:
    prompt = (args.out / "writer-prompt.txt").read_text(encoding="utf-8")
    reply = args.out / "writer-reply.json"
    print("calling Codex CLI once for the plan ...", flush=True)
    done = subprocess.run([args.codex, "exec", "--skip-git-repo-check", "-s", "read-only", "--ephemeral", "-C", str(args.out),
                           *(["--output-schema", str(args.out / "plan.schema.json")] if args.strict_schema else []), "-o", str(reply), prompt],
                          capture_output=True, text=True, timeout=1500, check=False)
    if done.returncode != 0 or not reply.exists():
        print(f"codex failed ({done.returncode}): {done.stderr[-400:]}")
        return 2
    plan, problems = script_prompt.parse_plan(reply.read_text(encoding="utf-8"))
    if plan is None:
        print("rejected:", *problems, sep="\n  ")
        return 1
    (args.out / "plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    print(f"plan ok: {plan.words} words, about {plan.estimated_seconds:.0f}s, {len(plan.images)} images", *problems, sep="\n  ")
    return 0


def cmd_check(args) -> int:
    plan = load_plan(args.plan)
    problems = schema.length_problems(plan)
    print(f"{plan.words} words, ~{plan.estimated_seconds:.0f}s, {len(plan.scenes)} scenes, {len(plan.images)} images")
    print(*(problems or ["length ok"]), sep="\n  ")
    return 1 if problems else 0


def provider_for(name: str, args) -> images.ImageProvider:
    # Generated pictures go through the library: prompt and character metadata are saved and nothing is drawn twice.
    if name == "codex-sheet":
        return images.CatalogedProvider(images.SheetImageProvider(codex=args.codex, max_images=args.max_images, workers=args.workers))
    if name == "codex":
        return images.CatalogedProvider(images.CodexImageProvider(codex=args.codex, max_images=args.max_images))
    return images.PlaceholderProvider() if name == "placeholder" else images.FolderProvider()


def load_music(path: Path, samples: int, rate: int):
    """A supplied track as a stereo bed of exactly ``samples``: decoded at ``rate``, looped (with a crossfade) or trimmed, faded in and out."""
    import numpy as np
    import soundfile as sf

    wav = path.with_name(path.stem + ".bed48k.wav")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-ar", str(rate), "-ac", "2", "-c:a", "pcm_f32le", str(wav)], check=True, timeout=600)
    data, _ = sf.read(str(wav), dtype="float32", always_2d=True)
    wav.unlink(missing_ok=True)
    if len(data) < 2 * rate:
        raise SystemExit(f"{path} is shorter than 2 s")
    fade = min(len(data) // 4, 3 * rate)
    while len(data) < samples:                      # loop with an equal-power crossfade so the seam is not heard
        ramp = np.linspace(0.0, 1.0, fade, dtype=np.float32)[:, None]
        data = np.concatenate([data[:-fade], data[-fade:] * np.cos(ramp * np.pi / 2) + data[:fade] * np.sin(ramp * np.pi / 2), data[fade:]])
    data = data[:samples].copy()
    n = min(2 * rate, samples // 4)
    data[:n] *= np.linspace(0, 1, n, dtype=np.float32)[:, None]
    data[-n * 2:] *= np.linspace(1, 0, n * 2, dtype=np.float32)[:, None]
    return data.T                                    # (2, n), the shape place_bed expects


def aspect_of(args) -> str:
    return "portrait" if getattr(args, "portrait", False) else "landscape"


def cmd_images(args) -> int:
    plan = load_plan(args.plan)
    folder = args.out / "images"
    storyboard.write_manifest(plan, folder, aspect_of(args))
    print(f"checklist: {folder}/CHECKLIST.md ({len(plan.images)} images)")
    if args.provider == "folder":
        _, missing = images.collect(storyboard.requests(plan, aspect_of(args)), images.FolderProvider(), folder)
        print(f"missing: {len(missing)}")
        return 0
    got, missing = images.collect(storyboard.requests(plan, aspect_of(args)), provider_for(args.provider, args), folder, workers=args.workers,
                                  log=lambda m: print(m, flush=True))
    print(f"made {len(got)}, missing {len(missing)}", *missing.values(), sep="\n  ")
    return 0 if not missing else 1


def spoken_chunks(plan: schema.DocuPlan) -> list[str]:
    """Exactly the sentences the shared speech path will send to the voice, in order."""
    from tubeforge.media import speech, speech_text

    limit = speech.configured_chunk_chars()
    return [chunk for scene in plan.scenes for chunk in speech_text.chunks(speech_text.prepare(scene.narration, plan.language), limit)]


def google_voice(args, plan: schema.DocuPlan):
    """Chirp 3 HD narration. Refuses to start when uncached characters exceed --max-chars (the Settings cap still applies)."""
    from tubeforge.media import voice as shared_voice
    from tubeforge.providers.voice import google_tts as g

    client = g.GoogleTtsClient(g.default_root())
    code = plan.voice.split("-Chirp3")[0] if "-Chirp3" in plan.voice else g.CHIRP_LANGUAGE
    lines, chars, bad = shared_voice.chirp_uncached(client, spoken_chunks(plan), plan.voice, language_code=code)
    print(f"Chirp voice {plan.voice}: {lines} sentences, {chars} uncached characters would be billed; Settings cap leaves {client.usage()['remaining']}", flush=True)
    if bad:
        raise SystemExit(f"{len(bad)} sentences carry more than one pronunciation entry; reword: {bad[0][:60]}")
    if chars > args.max_chars:
        raise SystemExit(f"Refusing: {chars} uncached characters exceed --max-chars {args.max_chars}.")
    return shared_voice.chirp_tts(client, language_code=code)


def cmd_voice_check(args) -> int:
    from tubeforge.media import voice as shared_voice
    from tubeforge.providers.voice import google_tts as g

    plan = load_plan(args.plan)
    client = g.GoogleTtsClient(g.default_root())
    code = plan.voice.split("-Chirp3")[0] if "-Chirp3" in plan.voice else g.CHIRP_LANGUAGE
    texts = spoken_chunks(plan)
    lines, chars, bad = shared_voice.chirp_uncached(client, texts, plan.voice, language_code=code)
    print(f"{lines} sentences, {sum(len(t) for t in texts)} characters in all, {chars} uncached (billable), usage {client.usage()}")
    print(f"{len(bad)} sentences with more than one pronunciation entry", *[b[:70] for b in bad[:5]], sep="\n  ")
    return 1 if bad else 0


def cmd_render(args) -> int:
    import numpy as np

    from tubeforge.docu import fx, run
    from tubeforge.media import mastering, mix as narration

    plan = load_plan(args.plan)
    try:
        fx.resolve(plan, args.fx_dir)
    except run.DocuError as error:
        raise SystemExit(str(error)) from error
    if args.fake_voice:
        def tts(text: str, voice: str):
            rate = 24000
            t = np.arange(int(0.4 * rate * max(1, len(text.split())))) / rate
            return (0.2 * np.sin(2 * np.pi * 170 * t)).astype(np.float32), rate
    else:
        from tubeforge.media import voice as shared_voice
        if args.tts == "google":
            tts = google_voice(args, plan)
        else:
            tts = shared_voice.kokoro_tts(args.kokoro_model, args.voices, speed=args.speed, lang=args.lang)

    aligner = None
    if not args.no_whisper and not args.no_captions:
        from tubeforge.media import word_timing
        aligner = word_timing.WhisperLineAligner(language="en")

    def master(raw, final):
        """Master as the Shorts do; only if the mix cannot reach the loudness gate, glue-compress it and try once more."""
        return narration.master_or_glue(raw, final)

    def polish(voice, rate):
        """The narration: polished, narrator-compressed and (unless --no-music) over an original ducked music bed."""
        from tubeforge.rendering.shorts.audio import synth_music

        bed = None
        if not args.no_music:
            length = len(voice) + rate  # one spare second: filtering may lengthen the stem slightly; place_bed trims the bed
            bed = load_music(args.music, length, rate) if args.music else synth_music(length, plan.title)[0]
        mixed = narration.narration_mix(voice, rate, bed, narrator_compression=True)
        mix = mixed.mix
        return (mix.T if mix.ndim == 2 else mix), mixed.voice

    from tubeforge.media import watermark as watermark_module
    mark = None
    if args.watermark_text:
        mark = watermark_module.Watermark(watermark_module.clean_text(args.watermark_text), args.watermark_position, args.watermark_font, args.watermark_color,
                                          args.watermark_weight, args.watermark_size, args.watermark_italic, args.watermark_opacity)

    outputs = run.run(plan, args.out, provider=provider_for(args.provider, args), tts=tts,
                      resample=lambda x, a, b: mastering.resample_soxr(x, a, b), master=master,
                      polish=polish, aligner=aligner, allow_short=args.allow_short, draft_substitute=args.draft,
                      size=(1080, 1920) if args.portrait else (1920, 1080), captions=not args.no_captions,
                      minimum=args.min_seconds, maximum=args.max_seconds, credits=args.music_credit, watermark=mark,
                      allow_placeholders=args.provider == "placeholder", log=lambda m: print(m, flush=True),
                      fx_dir=args.fx_dir, fonts_dir=args.fonts_dir)
    print(json.dumps(outputs.report, indent=2, default=str))
    print(f"final: {outputs.final}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", type=Path, required=True)
    common.add_argument("--codex", default="codex")
    p = sub.add_parser("prompt", parents=[common]); p.add_argument("--topic", required=True); p.add_argument("--minutes", type=float, default=10.0); p.add_argument("--notes", type=Path); p.set_defaults(fn=cmd_prompt)
    p = sub.add_parser("plan", parents=[common]); p.add_argument("--strict-schema", action="store_true", help="pass --output-schema (Codex may reject a Pydantic schema)"); p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("check"); p.add_argument("--plan", type=Path, required=True); p.set_defaults(fn=cmd_check)
    p = sub.add_parser("voice-check", help="count the Chirp characters a render would bill (no call)"); p.add_argument("--plan", type=Path, required=True); p.set_defaults(fn=cmd_voice_check)
    for name, fn in (("images", cmd_images), ("render", cmd_render)):
        p = sub.add_parser(name, parents=[common]); p.add_argument("--plan", type=Path, required=True)
        p.add_argument("--provider", choices=("folder", "codex", "codex-sheet", "placeholder"), default="folder"); p.add_argument("--max-images", type=int, default=12); p.add_argument("--workers", type=int, default=2); p.add_argument("--portrait", action="store_true", help="9:16 1080x1920 (a reel) instead of 16:9")
        p.set_defaults(fn=fn)
        if name == "render":
            p.add_argument("--fx-dir", type=Path, help="local effect clips and manifest.json")
            p.add_argument("--fonts-dir", type=Path, help="additional fonts for libass captions and overlays")
            p.add_argument("--tts", choices=("kokoro", "google"), default="kokoro", help="google = Chirp 3 HD with plan.voice as the Chirp voice name (billed per uncached character)"); p.add_argument("--max-chars", type=int, default=0, help="most uncached Chirp characters this run may bill (0 = none)")
            p.add_argument("--fake-voice", action="store_true"); p.add_argument("--no-whisper", action="store_true"); p.add_argument("--allow-short", action="store_true"); p.add_argument("--draft", action="store_true", help="substitute the nearest existing picture for any missing image; the report marks the film a draft")
            p.add_argument("--kokoro-model", type=Path, default=REPO / "models/kokoro-v1.0.int8.onnx"); p.add_argument("--voices", type=Path, default=REPO / "models/voices-v1.0.bin")
            p.add_argument("--speed", type=float, default=1.0); p.add_argument("--lang", default=None, help="Kokoro language code (default: hi for hm_/hf_ voices, en-gb for b*, else en-us)")
            p.add_argument("--no-captions", action="store_true"); p.add_argument("--no-music", action="store_true")
            p.add_argument("--watermark-text", default=None, help="draw this watermark text (one line, up to 40 characters); off unless given")
            p.add_argument("--watermark-position", default="top-left", help="top-left, top-center, top-right, middle-left, middle, middle-right, bottom-left, bottom-center, bottom-right or moving")
            p.add_argument("--watermark-font", default="inter", help="inter, roboto, open-sans, montserrat, poppins, oswald, playfair-display, bebas-neue or anton")
            p.add_argument("--watermark-color", default="white", help="white, cream, grey, cyan, amber, gold, green, red or dark")
            p.add_argument("--watermark-weight", type=int, default=700, help="300, 400, 500, 700 or 800")
            p.add_argument("--watermark-size", type=float, default=3.0, help="text height as a percentage of the frame width (1.8 to 6)")
            p.add_argument("--watermark-opacity", type=int, default=45, help="15 to 100")
            p.add_argument("--watermark-italic", action="store_true")
            p.add_argument("--music", type=Path, default=None, help="use this track as the bed instead of the generated one"); p.add_argument("--music-credit", default="", help="credit line for the description (title, artist, licence, link)")
            p.add_argument("--min-seconds", type=float, default=570.0); p.add_argument("--max-seconds", type=float, default=840.0)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
