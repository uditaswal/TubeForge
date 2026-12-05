"""Produce one Illustrated Cuts Short from a validated plan (stills cut every ~2.4 s, Hinglish captions, preset-driven audio).

An *additional* look beside Story and Kahani (``pipeline/registry.py`` key ``illustrated``). It reuses the shared spine
(``tubeforge.media``: voice polish and bed placement in ``mix``, two-pass master, ``finish``) and the Kahani helpers for sentence
splitting and music beds; nothing in the existing pipelines changes. Everything that touches a model or a provider is injected
(``tts``, ``image_provider``), so the run is testable with fakes and costs no tokens.

Audio comes from a named preset (``config/audio-presets.json``). The ``standard`` preset (the default when none is given) is the
spine's plain narration mix, so choosing no preset behaves like the other pipelines. It never approves or publishes anything: it writes
the files Day review reads and returns their paths.
"""
from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import soundfile as sf

from tubeforge.media import audio_presets, finish, mastering, mix as narration, speech, word_timing
from tubeforge.media.preset_mix import Cut, apply_preset
from tubeforge.pipeline.channel_safety import DISCLOSURE_TEXT
from tubeforge.pipeline.kahani_short import KahaniOutputs, _music_bed
from tubeforge.pipeline.music import MusicSelection
from tubeforge.pipeline.registry import ILLUSTRATED_PROMPT
from tubeforge.providers.content import kahani as writer
from tubeforge.rendering.illustrated import renderer, shots as shotplan, stills
from tubeforge.rendering.illustrated.schema import IllustratedPlan
from tubeforge.rendering.shorts import audio_health
from tubeforge.rendering.shorts.encode import RenderCancelled

VISUAL_STYLE = "illustrated-cuts"
SR = 48_000
LEAD_S = 0.4
TAIL_S = 0.8
SCENE_LEAD_S = 0.25                 # a scene's picture starts this long before its first word
MIN_SECONDS, MAX_SECONDS = 25.0, 90.0
SFX_ROOT = Path(__file__).resolve().parents[1] / "assets" / "sfx"

Tts = Callable[[str, str], tuple[np.ndarray, int]]   # (sentence, voice id) -> (mono samples, sample rate)
IllustratedOutputs = KahaniOutputs                    # same files the orchestrator and Day review already read


class IllustratedError(ValueError):
    pass


def synthesize(plan: IllustratedPlan, tts: Tts, preset: audio_presets.AudioPreset, *, ffmpeg: str,
               cancelled: Callable[[], bool]) -> tuple[np.ndarray, list[tuple[float, float, int]]]:
    """One TTS pass per sentence, placed with the preset's pauses: a longer one after the hook, a longer one before a reveal.

    Returns the narration at ``SR`` and ``(start, end, scene_index)`` for every sentence."""
    voice_id = preset.voice_id or plan.voice
    clips: list[tuple[int, np.ndarray]] = []
    for scene_index, scene in enumerate(plan.scenes):
        for sentence in writer.sentences(scene.narration):
            if cancelled():
                raise RenderCancelled("cancelled during voice synthesis")
            samples, rate = tts(sentence, voice_id)
            clip = speech.trim(mastering.resample_soxr(np.asarray(samples, dtype=np.float32), rate, SR, ffmpeg=ffmpeg, cancelled=cancelled), SR, threshold=0.012, lead=0.02, tail=0.05)
            if len(clip) < SR // 5:
                raise IllustratedError(f"the voice returned almost no audio for scene {scene_index + 1}: {sentence[:30]!r}")
            clips.append((scene_index, clip))
    gaps: list[float] = []
    for i, (scene_index, _) in enumerate(clips):
        if i == 0:
            gaps.append(0.0)
        elif scene_index == clips[i - 1][0]:
            gaps.append(preset.line_gap_s)
        elif plan.scenes[scene_index].dramatic:
            gaps.append(preset.reveal_gap_s)
        elif clips[i - 1][0] == 0:
            gaps.append(preset.hook_gap_s)
        else:
            gaps.append(preset.line_gap_s)
    total = LEAD_S + sum(len(c) / SR for _, c in clips) + sum(gaps) + TAIL_S
    voice = np.zeros(int(total * SR) + SR, dtype=np.float32)
    spans: list[tuple[float, float, int]] = []
    cursor = LEAD_S
    for (scene_index, clip), gap in zip(clips, gaps):
        cursor += gap
        start = int(cursor * SR)
        voice[start:start + len(clip)] += clip
        spans.append((round(cursor, 3), round(cursor + len(clip) / SR, 3), scene_index))
        cursor += len(clip) / SR
    return voice[: int((cursor + TAIL_S) * SR)], spans


def scene_times(spans: Sequence[tuple[float, float, int]], duration: float, scene_count: int) -> list[tuple[float, float]]:
    """(start, end) of every scene's picture on the timeline; scene 1 starts at 0."""
    first: dict[int, float] = {}
    for start, _, scene in spans:
        first.setdefault(scene, start)
    starts = [0.0] + [max(first[i] - SCENE_LEAD_S, 0.0) for i in range(1, scene_count)]
    ends = starts[1:] + [duration]
    return list(zip(starts, ends))


def _crossfade(first: np.ndarray, second: np.ndarray, at_s: float, fade_s: float = 1.5) -> np.ndarray:
    """``first`` until ``at_s``, ``second`` after, with an equal-power-ish fade across ``fade_s``."""
    n = min(len(first), len(second))
    t = np.arange(n) / SR
    ramp = np.clip((t - (at_s - fade_s)) / fade_s, 0.0, 1.0)
    return (first[:n] * np.cos(ramp * np.pi / 2) + second[:n] * np.sin(ramp * np.pi / 2)).astype(np.float32)


def package_metadata(plan: IllustratedPlan, sources: list[dict]) -> tuple[dict, dict]:
    hook = writer.sentences(plan.scenes[0].narration)[0]
    title_options = [plan.title] + ([hook] if hook != plan.title and len(hook) <= 100 else [])
    description = "\n\n".join(part for part in [
        hook,
        f"{plan.series_name}, part {plan.part}" if plan.series_name else "",
        DISCLOSURE_TEXT,
        "Illustrations are AI-generated.",
        "Sources:\n" + "\n".join(f"- {src.get('title') or src['source_id']} ({src.get('url', '')})" for src in sources) if sources else "",
    ] if part).replace("<", "").replace(">", "")
    return ({"title_options": title_options, "description": description[:4900], "tags": [t for t in [plan.series_name] if t][:15]},
            {"text_options": [" ".join(plan.title.split()[:3])]})


def build_content_package(plan: IllustratedPlan, sources: list[dict], preset_id: str) -> dict:
    metadata, thumbnail_brief = package_metadata(plan, sources)
    return {
        "schema_version": 1, "profile": ILLUSTRATED_PROMPT, "title": plan.title, "metadata": metadata, "thumbnail_brief": thumbnail_brief,
        "visual_style": VISUAL_STYLE, "audio_preset": preset_id,
        "script_sections": [{"scene_id": f"scene-{i + 1}", "narration": s.narration, "caption_lines": list(s.caption_lines),
                             "image_prompt": s.image_prompt, "dramatic": s.dramatic, "source_ids": list(s.source_ids)}
                            for i, s in enumerate(plan.scenes)],
        "request": {"sources": sources, "language": "hi", "series": plan.series_name or None, "part": plan.part},
        "illustrated_plan": plan.model_dump(mode="json"),
    }


def produce(
    plan: IllustratedPlan,
    out: Path,
    *,
    sources: list[dict],
    tts: Tts,
    image_provider,
    audio_preset: str | None = None,
    presets_path: Path | None = None,
    max_images: int | None = None,
    music_selection: MusicSelection | None = None,
    climax_music_selection: MusicSelection | None = None,
    width: int = 1080,
    height: int = 1920,
    fps: int = 24,
    ffmpeg: str = "ffmpeg",
    cancelled: Callable[[], bool] = lambda: False,
    voice_model_name: str = "kokoro-v1.0",
    alignment_cache: Path = Path("data/benchmark/models"),
    min_seconds: float = MIN_SECONDS,
    max_seconds: float = MAX_SECONDS,
) -> IllustratedOutputs:
    def check_cancelled():
        if cancelled():
            raise RenderCancelled("Illustrated production cancelled or worker ownership lost")

    check_cancelled()
    preset = audio_presets.get(audio_preset, presets_path)    # None or 'standard' = the spine's plain mix; unknown ids raise KeyError
    known = {s["source_id"] for s in sources}
    unknown = sorted({sid for scene in plan.scenes for sid in scene.source_ids} - known)
    if unknown:
        raise IllustratedError(f"scenes cite sources that were not supplied: {unknown}")
    started = time.monotonic()
    out.mkdir(parents=True, exist_ok=True)
    mix_dir = out / "reference" / "mix"
    mix_dir.mkdir(parents=True, exist_ok=True)

    voice, spans = synthesize(plan, tts, preset, ffmpeg=ffmpeg, cancelled=cancelled)
    duration = len(voice) / SR
    if not min_seconds <= duration <= max_seconds:
        raise IllustratedError(f"the Short would be {duration:.1f} s; it must be {min_seconds:.0f}-{max_seconds:.0f} s")
    times = scene_times(spans, duration, len(plan.scenes))
    shots = shotplan.shot_plan(times)

    check_cancelled()
    bed, music, music_license = _music_bed(music_selection or MusicSelection("synthesized"), len(voice), plan.title,
                                           ffmpeg=ffmpeg, cancelled=cancelled)
    if climax_music_selection is not None and preset.climax_start_scene is not None and preset.climax_start_scene < len(times):
        climax_bed, climax_music, climax_license = _music_bed(climax_music_selection, len(voice), plan.title, ffmpeg=ffmpeg, cancelled=cancelled)
        bed = _crossfade(bed, climax_bed, times[preset.climax_start_scene][0] - 1.0)
        music = {"mode": "two-track", "intimate": music, "climax": climax_music}
        music_license = [music_license, climax_license]
    mixed = narration.narration_mix(voice, SR, bed, ffmpeg=ffmpeg, cancelled=cancelled)
    if preset.id == "standard":
        mix = mixed.mix
    else:
        placed = mixed.bed if mixed.bed is not None else np.zeros(len(mixed.voice), dtype=np.float32)
        placed = placed if placed.ndim == 1 else placed.mean(0)
        voice_stem = mixed.voice if mixed.voice.ndim == 1 else mixed.voice.mean(0)
        cuts = [Cut(t=s.start, scene_start=s.scene_start) for s in shots[1:]]
        mix = apply_preset(preset, voice=voice_stem, placed_bed=placed, rate=SR, scene_starts=[t[0] for t in times], cuts=cuts,
                           dramatic_scenes={i for i, s in enumerate(plan.scenes) if s.dramatic}, sfx_dir=SFX_ROOT / (preset.sfx_pack or "epic"))
    raw, mix_wav = mix_dir / "mix-raw.wav", mix_dir / "mix.wav"
    sf.write(raw, mix, SR, subtype="FLOAT")
    sf.write(mix_dir / "voice.wav", mixed.voice, SR, subtype="FLOAT")
    mastered = narration.master_or_glue(raw, mix_wav, ffmpeg=ffmpeg, rate=SR, cancelled=cancelled)

    check_cancelled()
    sentences = [text for scene in plan.scenes for text in writer.sentences(scene.narration)]
    lines = [word_timing.LineSpan(text, a, b, scene)
             for text, (a, b, scene) in zip(sentences, spans, strict=True)]
    aligned = word_timing.align_local_lines(mix_dir / "voice.wav", lines, cache_root=alignment_cache, cancelled=cancelled)
    cues = [(i, cue) for i, (scene, (a, b)) in enumerate(zip(plan.scenes, times, strict=True))
            for cue in renderer.phrase_timings(scene.caption_lines, a, b, [w for w in aligned.words if w.scene == i], scene=i)]
    events = [(cue.start, cue.end, cue.phrase.split("|")) for _, cue in cues]
    images = stills.collect_stills(plan, out / "stills", image_provider, max_images)
    silent = out / "silent.mp4"
    renderer.render_silent(plan, shots, times, images, silent, events=events, width=width, height=height, fps=fps, ffmpeg=ffmpeg, cancelled=cancelled)
    check_cancelled()
    final = out / "final.mp4"
    try:
        finish.mux(silent, mix_wav, final, ffmpeg=ffmpeg, cancelled=cancelled)
    except FileNotFoundError as error:
        raise IllustratedError(str(error)) from error
    silent.unlink(missing_ok=True)
    encoded = finish.encoded_loudness(final, ffmpeg=ffmpeg, cancelled=cancelled)
    if not finish.within_shorts_gate(encoded):
        raise IllustratedError(f"the encoded audio is outside the Shorts loudness gate: {encoded['input_i']:.2f} LUFS, {encoded['input_tp']:.2f} dBTP")
    thumbnail = out / "thumbnail.jpg"
    try:
        finish.thumbnail(final, thumbnail, ffmpeg=ffmpeg, cancelled=cancelled)
    except FileNotFoundError as error:
        raise IllustratedError(str(error)) from error

    check_cancelled()
    timeline = out / "timeline.json"
    timeline.write_text(json.dumps({
        "fps": fps, "duration": round(duration, 3), "visual_style": VISUAL_STYLE, "audio_preset": preset.id,
        "scenes": [{"id": i + 1, "start": round(a, 3), "end": round(b, 3)} for i, (a, b) in enumerate(times)],
        "shots": [{"start": round(s.start, 3), "dur": round(s.dur, 3), "scene": s.scene_index + 1, "framing": s.framing} for s in shots],
        "voice_lines": [{"start": line.start, "end": line.end, "scene": line.scene + 1, "text": line.text} for line in lines],
        "captions": [{"scene": i + 1, "text": cue.phrase, "start": cue.start, "end": cue.end,
                      "timing": cue.timing_source}
                     for i, cue in cues],
    }, indent=1), encoding="utf-8")
    content_package = out / "content_package.json"
    content_package.write_text(json.dumps(build_content_package(plan, sources, preset.id), ensure_ascii=False, indent=2), encoding="utf-8")

    health = audio_health.scan_wav(mix_dir / "voice.wav", scene_starts=tuple(a for a, _ in times))
    voice_license = {"asset": "voice", "provider": "kokoro", "model": voice_model_name, "voice_id": preset.voice_id or plan.voice,
                     "note": "Kokoro-82M (Apache-2.0) run locally; synthetic narration, disclose as such"}
    voice_licenses = getattr(tts, "license_entries", None)
    voice_licenses = voice_licenses(voice_license) if callable(voice_licenses) else [voice_license]
    provenance = {
        "audio_preset": preset.id, "preset_fields": {k: getattr(preset, k) for k in preset.__dataclass_fields__},
        "narration_health": health, "sfx_pack": preset.sfx_pack,
        "audio_licenses": [music_license, *voice_licenses, {"asset": "sfx", "pack": preset.sfx_pack,
                           "note": "generated locally with earshot, see src/tubeforge/assets/sfx/epic/README.md"}],
        "images": {"provider": getattr(image_provider, "name", "unknown"), "count": len(images), "note": "AI-generated illustrations, disclose as such"},
        "music": music, "mix_chain": {"voice": mastering.VOICE_POLISH, "music_carve": mastering.MUSIC_CARVE},
        "input_measurement": mastered["input_measurement"], "mastered_measurement": mastered["mastered_measurement"], "mastering": mastered["mastering"],
        "mix_sha256": hashlib.sha256(mix_wav.read_bytes()).hexdigest(),
    }
    audio_provenance = mix_dir / "audio-provenance.json"
    audio_provenance.write_text(json.dumps(provenance, indent=2, default=str) + "\n", encoding="utf-8")
    raw.unlink(missing_ok=True)
    (out / "quality_report.json").write_text(json.dumps({"reference_qa": {"loudness": {k: round(float(v), 3) for k, v in encoded.items()}}}, indent=2) + "\n", encoding="utf-8")
    report = {"duration_s": round(duration, 2), "scenes": len(plan.scenes), "shots": len(shots), "audio_preset": preset.id,
              "visual_style": VISUAL_STYLE, "lufs": round(float(encoded["input_i"]), 2), "true_peak_db": round(float(encoded["input_tp"]), 2),
              "seconds": round(time.monotonic() - started, 1)}
    return IllustratedOutputs(out, final, content_package, thumbnail, audio_provenance, timeline, report)
