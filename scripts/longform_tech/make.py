#!/usr/bin/env python3
"""Make a ProtoTech long-form 16:9 explainer from config/longform-tech/<slug>/spec.json (docs/longform-tech.md).

    PYTHONPATH=src .venv-benchmark/bin/python scripts/longform_tech/make.py config/longform-tech/observability data/longform-tech/observability \
        --chapters c00,c01 --stages check,art,voice,align,frames,audio,mux

Stages skip finished work (voice and art are cached, so nothing paid is repeated). --chapters limits a pilot to some chapters.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from tubeforge.pipeline import longform_tech as lf  # noqa: E402
from tubeforge.pipeline import longform_verify as verify  # noqa: E402
from tubeforge.pipeline import telemetry as tel  # noqa: E402
from tubeforge.rendering.tech import frames  # noqa: E402

ALL = ("check", "art", "voice", "align", "frames", "audio", "mux", "describe", "quizzes")

# Existing projects predate the proof gate. New projects remain gated by default.
LEGACY_UNPROVEN = frozenset({"dsa-day01", "laravel", "observability", "system-design-demo"})


def requires_proofs(folder: Path) -> bool:
    folder = folder.resolve()
    legacy = (ROOT / "config" / "longform-tech" / folder.name).resolve()
    return not (folder == legacy and folder.name in LEGACY_UNPROVEN and not (folder / "proofs.py").exists())


_ALLOWED_ENV_KEYS = (
    "GOOGLE_TTS_API_KEY",
    "TUBEFORGE_VERTEX_VEO_KEY",
    "TUBEFORGE_VERTEX_VEO_PROJECT",
    "TUBEFORGE_VERTEX_VEO_LOCATION",
)


def load_key() -> None:
    """Read only allowed TTS/Vertex env keys from .env (never source the file, never print secrets)."""
    missing = [k for k in _ALLOWED_ENV_KEYS if not os.environ.get(k)]
    if not missing:
        return
    env = ROOT / ".env"
    if env.is_file():
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            for key in missing:
                if line.startswith(f"{key}=") and not os.environ.get(key):
                    os.environ[key] = line.split("=", 1)[1].strip().strip('"').strip("'")


def blocked(work: Path, gate: str, problems: list[str]) -> bool:
    report = work / f"gate-{gate}.txt"
    report.write_text("\n".join(problems) + "\n" if problems else "pass\n", encoding="utf-8")
    if problems:
        print(f"GATE FAILED ({gate}): {len(problems)} problem(s), nothing further was done. {report}")
        for line in problems:
            print("  -", line)
    return bool(problems)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--chapters", default="")
    ap.add_argument("--stages", default=",".join(ALL))
    ap.add_argument("--art", default="", help="only these art names")
    ap.add_argument("--music-root", action="append", type=Path, default=[])
    ap.add_argument("--stills", action="store_true", help="one still per beat + contact sheet, then stop")
    ap.add_argument("--from-scene", type=int, default=None)
    ap.add_argument("--to-scene", type=int, default=None)
    ap.add_argument("--voice-engine", choices=("chirp", "gemini", "kokoro"), default=None, help="override the spec's voice_engine (gemini = Vertex Gemini TTS, kokoro = free local stand-in)")
    a = ap.parse_args()
    stages = set(a.stages.split(","))
    spec = json.loads((a.folder / "spec.json").read_text(encoding="utf-8"))
    if a.voice_engine:
        spec["voice_engine"] = a.voice_engine
    beats = lf.parse_script(a.folder / spec["script"])
    if a.chapters:
        keep = set(a.chapters.split(","))
        beats = [b for b in beats if b.chapter in keep]
    work = a.out.resolve()
    work.mkdir(parents=True, exist_ok=True)
    tracker = tel.RunTracker(
        work,
        slug=str(spec.get("slug") or a.folder.name),
        title=str(spec.get("title") or a.folder.name),
        pipeline="longform-tech",
        root=ROOT,
        meta={"config": str(a.folder), "theme": spec.get("theme", ""), "voice_engine": spec.get("voice_engine", "chirp")},
    )
    chars = sum(len(t) for b in beats for t, _ in b.chunks)
    words = sum(len(b.text.split()) for b in beats)
    print(f"{len(beats)} beats, {words} words, {chars} characters to voice (cached chunks are free)")
    gated = requires_proofs(a.folder)
    with tracker.step("check", provider="local", model="longform-verify") as st:
        if gated:
            notes: list[str] = []
            if blocked(work, "content", verify.check_content(beats, a.folder, notes)):
                tracker.finish("failed")
                return 1
            print(f"gate: content proofs pass ({len(notes)} scenes marked as invented examples or advice)")
        else:
            print("WARNING: legacy project has no correctness proofs; output is not gate-verified.")
        st.detail = {"beats": len(beats), "words": words, "chars": chars}
    if "check" in stages:
        kinds = sorted({b.kind for b in beats})
        print("scene kinds:", ", ".join(kinds))
    if "art" in stages:
        names = [n for n in (a.art.split(",") if a.art else []) if n] or sorted({b.params.get("img") for b in beats if b.params.get("img")})
        with tracker.step("art", provider="codex-image", model="image-gen") as st:
            res = lf.draw_art(spec, work / "art", names)
            st.images_count = len(res) if isinstance(res, (list, dict)) else 0
            st.estimated_cost_usd, st.cost_basis = tel.estimate_image_cost(st.images_count, "codex-image")
            print("art:", res)
    if "voice" in stages:
        engine = str(spec.get("voice_engine") or "chirp").lower()
        if engine != "kokoro":
            load_key()
        v_provider = "vertex-gemini-tts" if engine == "gemini" else ("kokoro" if engine == "kokoro" else "google-cloud-tts")
        v_model = spec.get("voice_model") or ("gemini-2.5-flash-tts" if engine == "gemini" else ("kokoro-v1.0" if engine == "kokoro" else "chirp3-hd"))
        with tracker.step("voice", provider=v_provider, model=v_model) as st:
            records = lf.synthesize(beats, spec, work)
            (work / "voice.json").write_text(json.dumps(records, indent=1), encoding="utf-8")
            if (work / "voice-metrics.json").is_file():
                vm = json.loads((work / "voice-metrics.json").read_text(encoding="utf-8"))
                st.provider = vm.get("provider", v_provider)
                st.model = vm.get("model", v_model)
                st.characters = int(vm.get("characters", 0))
                st.input_tokens = int(vm.get("input_tokens", 0))
                st.output_tokens = int(vm.get("output_tokens", 0))
                st.cache_hits = int(vm.get("cache_hits", 0))
                st.audio_seconds = float(vm.get("audio_seconds", 0.0))
                st.estimated_cost_usd, st.cost_basis = tel.estimate_voice_cost(
                    model=st.model, characters=st.characters, input_tokens=st.input_tokens, output_tokens=st.output_tokens,
                )
    if "align" in stages:
        with tracker.step("align", provider="local", model="faster-whisper-small") as st:
            records = json.loads((work / "voice.json").read_text(encoding="utf-8"))
            voice, placed = lf.assemble(beats, records, work)
            import soundfile as sf
            words_, report = lf.align_words(voice, placed)  # aligned on the narration alone
            tail = lf.end_screen_seconds(spec)
            if tail:  # silent end card: room for YouTube's subscribe + recommended-video elements; the music bed carries on
                import numpy as np
                voice = np.concatenate([voice, np.zeros(int(tail * 48000), dtype=voice.dtype)])
            sf.write(str(work / "voice.wav"), voice, 48000, subtype="PCM_16")
            timeline = lf.build_timeline(beats, voice, placed, words_, spec)
            timeline["alignment"] = report
            (work / "timeline.json").write_text(json.dumps(timeline), encoding="utf-8")
            lf.srt(words_, work / "captions.srt")
            (work / "chapters.txt").write_text(lf.youtube_chapters(timeline) + "\n", encoding="utf-8")
            st.audio_seconds = float(timeline["total"])
            st.detail = {"alignment": report}
            print(f"timeline {timeline['total']:.1f}s, alignment {report}")
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8")) if (work / "timeline.json").is_file() else None
    lf.copy_assets(ROOT, a.folder, work)
    page = frames.stage_page(ROOT / "src/tubeforge/rendering/tech/longform_kit.html", work, "kit.html",
                             {"BRAND": spec.get("brand", "ProtoTech"), "TOPIC": spec.get("topic", "Tech")})
    if a.stills and timeline:
        paths = frames.render_stills(page, timeline, work / "stills", offset=None, width=1920, height=1080)
        frames.contact_sheet(paths, work / "stills-sheet.png", columns=4, width=480)
        print(f"stills: {len(paths)} -> {work / 'stills-sheet.png'}")
        tracker.finish("completed")
        return 0
    video_fresh = (work / "video.mp4").is_file() and (work / "timeline.json").is_file() and (work / "video.mp4").stat().st_mtime > (work / "timeline.json").stat().st_mtime
    if "frames" in stages and timeline and not video_fresh:  # a picture older than the timeline is stale; never reuse it
        with tracker.step("frames", provider="local", model="chromium-ffmpeg-1080p30") as st:
            if gated:
                faults = verify.check_timed(beats, timeline) + frames.audit_scenes(page, timeline, work, width=1920, height=1080)
                if blocked(work, "screen", faults):
                    tracker.finish("failed")
                    return 1
            n = frames.render_frames_resumable(page, timeline, work / "video.mp4", width=1920, height=1080, crf=16, log=lambda m: print(m, flush=True))
            st.detail = {"frames": n}
            print(f"frames: {n}")
    if "audio" in stages and timeline:  # always remix when asked: a cached master from an earlier cut once truncated the film
        with tracker.step("audio", provider="local", model="tubeforge-media-mix") as st:
            voice, _ = lf.read_wav(work / "voice.wav")
            roots = a.music_root or [ROOT / "data/music"]
            report = lf.mix_audio(voice, timeline, spec, ROOT, roots, work)
            (work / "audio-report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
            st.audio_seconds = float(timeline["total"])
    if "mux" in stages and (work / "video.mp4").is_file() and (work / "master.wav").is_file():
        with tracker.step("mux", provider="local", model="ffmpeg-mux-qa") as st:
            from tubeforge.media import finish
            finish.mux(work / "video.mp4", work / "master.wav", work / "final.mp4", seconds=3600)
            qa = lf.check_final(work / "final.mp4", expected_seconds=timeline["total"] if timeline else None)
            (work / "qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
            st.detail = {"qa_status": qa["status"]}
            print("QA", qa["status"], "; ".join(f"{c['check']} {c['status']} ({c['detail']})" for c in qa["checks"]))
    if "describe" in stages and timeline:
        with tracker.step("describe", provider="local", model="publish-gate") as st:
            text = lf.description(spec, timeline)
            if gated and blocked(work, "publish", verify.check_publish(beats, spec, text)):
                (work / "description.txt").unlink(missing_ok=True)  # never leave an older one that looks ready to paste
                tracker.finish("failed")
                return 1
            (work / "description.txt").write_text(text, encoding="utf-8")
            (work / "tags.txt").write_text(", ".join(spec.get("youtube", {}).get("tags", [])) + "\n", encoding="utf-8")
            print(f"description -> {work / 'description.txt'}")
    if "quizzes" in stages and timeline and (a.folder / "quiz.json").is_file():
        with tracker.step("quizzes", provider="local", model="quiz-align") as st:
            from tubeforge.pipeline import quizzes as qz
            placed = qz.resolve(json.loads((a.folder / "quiz.json").read_text(encoding="utf-8"))["quizzes"], timeline["words"], timeline["total"],
                                timeline["total"] - timeline.get("end_screen", 0))
            (work / "quiz.md").write_text(qz.markdown(spec["title"], placed), encoding="utf-8")
            (work / "quizzes.csv").write_text(qz.csv_text(placed), encoding="utf-8")
            print(f"quizzes -> {work / 'quiz.md'} ({len(placed)} at {', '.join(qz.stamp(p['t']) for p in placed)})")
    if "website" in stages:
        with tracker.step("website", provider="local", model="prototech-website-exporter") as st:
            from tubeforge.core import runtime_settings
            from tubeforge.website import discover_longform_episode, export_bundle

            shared_cfg = runtime_settings.shared()
            export_dir_cfg = Path(str(shared_cfg.value("website.export_dir", "data/website-content")))
            export_root = export_dir_cfg if export_dir_cfg.is_absolute() else ROOT / export_dir_cfg
            repo_path = str(shared_cfg.value("website.repo_path", "") or "").strip() or None
            base_url = str(shared_cfg.value("website.base_url", "https://prototech.co.in"))
            source = discover_longform_episode(a.folder, work, base_url=base_url, repo_root=ROOT)
            res = export_bundle(source, export_root, repo_path=repo_path)
            st.detail = {
                "slug": res.bundle.slug,
                "bundle_dir": str(res.bundle_dir),
                "validation_ok": res.validation.ok,
                "contract_status": res.validation.contract_status,
                "status": res.publish_state["status"],
            }
            print(f"website -> {res.bundle_dir} (ok={res.validation.ok}, status={res.publish_state['status']})")
            if not res.validation.ok:
                problems = [f"{e.code}: {e.message}" for e in res.validation.errors]
                blocked(work, "website", problems)
                tracker.finish("failed")
                return 1
    tracker.finish("completed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
