"""Run the documentary pipeline for one plan. Every external piece is injected, so the whole run is testable with fakes.

Stages (each writes its result into the run folder, so a restart resumes): images -> narration -> timing -> captions ->
audio master -> shots -> final video -> description with chapters and sources. It never approves or publishes anything.
"""
from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from . import images as images_mod
from . import fx, overlays, render, storyboard, timeline
from .schema import DocuError, DocuPlan, length_problems
from .timeline import HEIGHT, WIDTH

SR = 48_000
LINE_GAP_S = 0.22
Tts = Callable[[str, str], tuple[np.ndarray, int]]          # (sentence, voice id) -> (mono samples, sample rate)
Resample = Callable[[np.ndarray, int, int], np.ndarray]


@dataclass(frozen=True)
class DocuOutputs:
    directory: Path
    final: Path
    description: Path
    timeline: Path
    report: dict


def substitute_missing(plan: DocuPlan, available: set[str]) -> tuple[DocuPlan, dict[str, str]]:
    """Draft only: point scenes at the nearest picture that exists. For each missing id use, in order, an available image in
    the same scene, else the last available image shown before it, else the next one shown. Returns (plan, missing -> used)."""
    order: list[str] = []
    for scene in plan.scenes:
        order += [ref for ref in scene.images if ref in available and (not order or order[-1] != ref)]
    if not order:
        raise DocuError("no images at all: nothing to substitute")
    chosen: dict[str, str] = {}
    data = plan.model_dump()
    last = order[0]
    for chapter in data["chapters"]:
        for scene in chapter["scenes"]:
            here = [ref for ref in scene["images"] if ref in available]
            new = []
            for ref in scene["images"]:
                if ref in available:
                    last = ref
                    new.append(ref)
                else:
                    pick = here[0] if here else last
                    chosen[ref] = pick
                    new.append(pick)
            scene["images"] = new
    used = {ref for chapter in data["chapters"] for scene in chapter["scenes"] for ref in scene["images"]}
    data["images"] = [image for image in data["images"] if image["id"] in used]
    return DocuPlan.model_validate(data), chosen


def synthesize_scenes(plan: DocuPlan, tts: Tts, resample: Resample, *, prepare: bool = True) -> dict[str, np.ndarray]:
    """Voice each scene through the shared speech path (``media.speech``) at SR; a scene is its chunks joined by LINE_GAP_S of silence.

    ``prepare`` applies the English spoken form (acronyms, numbers, times). Callers turn it off when burned captions are built from
    the same words, because the captions would then show the spoken form.
    """
    from tubeforge.media import speech

    speaker = speech.Speaker(tts, rate=SR, resample=resample, lang=plan.language)
    try:
        return {scene.id: speaker.say_joined(scene.narration, plan.voice, gap=LINE_GAP_S, prepare=prepare) for scene in plan.scenes}
    except speech.SpeechError as error:
        raise DocuError(str(error)) from error


def place_voice(plan: DocuPlan, voices: dict[str, np.ndarray], tl: timeline.Timeline) -> np.ndarray:
    track = np.zeros(round(tl.duration * SR) + SR, dtype=np.float32)
    for scene in plan.scenes:
        begin = round(tl.scene_starts[scene.id] * SR)
        clip = voices[scene.id]
        track[begin:begin + len(clip)] += clip
    return track


def scene_lines(plan: DocuPlan, voices: dict[str, np.ndarray], tl: timeline.Timeline, alignment) -> list:
    lines = []
    for number, scene in enumerate(plan.scenes):
        start = tl.scene_starts[scene.id]
        lines.append(alignment.LineSpan(scene.narration, start, start + len(voices[scene.id]) / SR, number))
    return lines


def chapter_stamps(plan: DocuPlan, tl: timeline.Timeline) -> list[tuple[str, float]]:
    return [(chapter.title, tl.scene_starts[chapter.scenes[0].id]) for chapter in plan.chapters]


def clock(seconds: float) -> str:
    seconds = int(round(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


def description_text(plan: DocuPlan, tl: timeline.Timeline, credits: str = "", fx_credits: tuple[str, ...] = ()) -> str:
    chapters = "\n".join(f"{clock(0 if i == 0 else start)} {title}" for i, (title, start) in enumerate(chapter_stamps(plan, tl)))
    sources = "\n".join(f"- {s.title}{' ' + s.url if s.url else ''}" for s in plan.sources)
    return (f"{plan.hook_question}\n\n{plan.title}\n\nChapters\n{chapters}\n\nSources\n{sources}\n\n"
            "Narration is an AI voice and the pictures are AI-generated illustrations.\n"
            + (f"\nMusic: {credits}\n" if credits else "")
            + "".join(f"\nVisual effects: {credit}\n" for credit in fx_credits))


def run(plan: DocuPlan, folder: Path, *, provider: images_mod.ImageProvider, tts: Tts, resample: Resample,
        master: Callable[[Path, Path], dict], polish: Callable[[np.ndarray, int], np.ndarray] = lambda v, r: v,
        aligner=None, allow_short: bool = False, allow_placeholders: bool = False, draft_substitute: bool = False, size: tuple[int, int] = (WIDTH, HEIGHT), captions: bool = True, watermark=None,
        minimum: float = 570.0, maximum: float = 840.0, credits: str = "", runner: render.Runner = render.run_ffmpeg,
        ffmpeg: str = "ffmpeg", fonts_dir: Path | None = None, log: Callable[[str], None] = lambda message: None,
        cancelled: Callable[[], bool] = lambda: False, fx_dir: Path | None = None) -> DocuOutputs:
    from tubeforge.media import word_timing as alignment   # imported here so importing this package stays light

    started = time.monotonic()
    effects, fx_credits = fx.resolve(plan, fx_dir)
    folder.mkdir(parents=True, exist_ok=True)
    problems = length_problems(plan, minimum=minimum, maximum=maximum)
    if problems and not allow_short:
        raise DocuError("; ".join(problems))
    (folder / "plan.json").write_text(plan.model_dump_json(indent=2), encoding="utf-8")

    image_dir = folder / "images"
    aspect = "portrait" if size[1] > size[0] else "landscape"
    storyboard.write_manifest(plan, image_dir, aspect)
    got, missing = images_mod.collect(storyboard.requests(plan, aspect), provider, image_dir)
    substituted: dict[str, str] = {}
    if missing and not draft_substitute:
        raise DocuError("missing images: " + "; ".join(f"{key} ({why})" for key, why in missing.items()))
    if missing:
        plan, substituted = substitute_missing(plan, set(got))
        got = {key: path for key, path in got.items() if key in {image.id for image in plan.images}}
        log(f"DRAFT: {len(substituted)} missing images substituted: {substituted}")
    placeholders = sorted(key for key, path in got.items() if images_mod.is_placeholder(path))
    if placeholders and not allow_placeholders:
        raise DocuError(f"placeholder images would be published: {placeholders}")
    log(f"images ready: {len(got)}")

    voices = synthesize_scenes(plan, tts, resample, prepare=not captions)   # burned captions show the written words, so they keep them
    seconds = {scene_id: len(clip) / SR for scene_id, clip in voices.items()}
    tl = timeline.build(plan, seconds)
    log(f"narration {sum(seconds.values()):.0f}s, film {tl.duration:.0f}s, {len(tl.shots)} shots")

    track = place_voice(plan, voices, tl)
    voice_wav = folder / "voice.wav"
    sf.write(str(voice_wav), track, SR, subtype="PCM_24")
    ass: Path | None = None
    words = []
    if captions:
        result = alignment.align_lines(voice_wav, scene_lines(plan, voices, tl, alignment), aligner=aligner, model_name=getattr(aligner, "model", None), log=log)
        words = [(w.word, w.start, w.end) for w in result.words]
    else:
        result = alignment.AlignmentResult((), "none (no captions)", None, (), 0.0)
    if captions or any(scene.overlays for scene in plan.scenes):
        overlay_lines, overlay_styles = overlays.build(plan, tl, seconds, width=size[0], height=size[1])
        ass = folder / "captions.ass"
        ass.write_text(timeline.ass_document(
            timeline.chunk_words(words), chapter_stamps(plan, tl) if captions else [], width=size[0], height=size[1],
            overlay_lines=overlay_lines, overlay_styles=overlay_styles,
        ), encoding="utf-8")

    raw = folder / "mix-raw.wav"
    polished = polish(track, SR)          # the mix, or (mix, voice stem): the stem is what clarity metrics compare the mix against
    mix, stem = polished if isinstance(polished, tuple) else (polished, track)
    sf.write(str(voice_wav), np.asarray(stem, dtype=np.float32), SR, subtype="PCM_24")
    sf.write(str(raw), np.asarray(mix, dtype=np.float32), SR, subtype="PCM_24")
    mastered = folder / "mix.wav"
    audio_report = master(raw, mastered)

    clips = render.render_shots(tl.shots, got, folder / "shots", runner=runner, ffmpeg=ffmpeg, cancelled=cancelled, size=size, effects_by_scene=effects,
                                progress=lambda done, total: log(f"shot {done}/{total}") if done % 10 == 0 or done == total else None)
    silent = render.concat(clips, folder / "silent.mp4", runner=runner, ffmpeg=ffmpeg)
    if watermark is not None:   # a tubeforge.media.watermark.Watermark; one extra video pass
        from tubeforge.media import watermark as watermark_module
        marked = folder / "silent-marked.mp4"
        windows = [(tl.scene_starts[s.id], tl.scene_starts[n.id] if n is not None else tl.duration) for s, n in zip(plan.scenes, [*plan.scenes[1:], None])]
        watermark_module.apply(silent, marked, watermark, windows=windows, ffmpeg=ffmpeg, cancelled=cancelled)
        marked.replace(silent)
    final = render.mux(silent, mastered, ass, folder / "final.mp4", runner=runner, ffmpeg=ffmpeg, fonts_dir=fonts_dir, size=size)
    silent.unlink(missing_ok=True)

    description = folder / "description.txt"
    description.write_text(description_text(plan, tl, credits, fx_credits), encoding="utf-8")
    tl_path = folder / "timeline.json"
    tl_path.write_text(json.dumps({"duration": tl.duration, "scene_starts": tl.scene_starts,
                                   "shots": [s.__dict__ for s in tl.shots]}, indent=2), encoding="utf-8")
    report = {"seconds": tl.duration, "shots": len(tl.shots), "images": len(got), "placeholders": placeholders,
              "alignment": result.method, "alignment_fallbacks": list(result.fallback_reasons), "audio": audio_report,
              "speech_prep": "off (captions use the written words)" if captions else "on", "draft": bool(substituted), "substituted_images": substituted, "elapsed": round(time.monotonic() - started, 1), "image_provider": provider.name}
    (folder / "report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return DocuOutputs(folder, final, description, tl_path, report)
