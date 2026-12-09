"""Produce one kahani Short from a validated plan: voice, word timing, captions, clear master, render, mux, Day-review files.

Everything that touches a model or a browser is injected (``tts``, ``aligner``, ``renderer``), so the whole run is testable with
fakes and costs no tokens. The orchestrator hook and the Batch plans select that start it for a job are separate, later wiring.
It never approves anything and never publishes: it writes the files Day review reads (``final.mp4``, ``content_package.json``,
``thumbnail.jpg``, ``reference/mix/audio-provenance.json``) and returns their paths.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import numpy as np
import soundfile as sf

from tubeforge.pipeline.channel_safety import DISCLOSURE_TEXT
from tubeforge.providers.content import kahani as writer, virality
from tubeforge.media import delivery as delivery_module, emphasis, finish, mastering, mix as narration, speech
from tubeforge.media import watermark as watermark_module
from tubeforge.media import word_timing as alignment
from tubeforge.rendering.kahani import captions
from tubeforge.rendering.shorts import audio_health
from tubeforge.rendering.kahani.schema import KahaniPlan, narration_words, normalize
from tubeforge.rendering.shorts.audio import load_track_bed, synth_music
from tubeforge.rendering.shorts.encode import file_hash
from tubeforge.pipeline.music import MusicSelection

SR = 48_000
LEAD_S = 0.5
LINE_GAP_S = speech.LINE_GAP_S
SCENE_GAP_S = 0.55
TAIL_S = 0.8   # the narration stem must have no silent gap of 1 s or more (om-video-quality audio-silence)
SCENE_LEAD_S = 0.45
VOICE_PEAK = 0.75
MIN_SECONDS, MAX_SECONDS = 30.0, 70.0
PROFILE = writer.PROFILE

Tts = Callable[[str, str], tuple[np.ndarray, int]]   # (sentence, voice id) -> (mono float samples, sample rate)


@dataclass(frozen=True)
class SceneTiming:
    index: int          # 0-based
    start: float
    end: float
    voice_start: float
    voice_end: float


@dataclass(frozen=True)
class RenderPlan:
    plan: KahaniPlan
    scenes: tuple[SceneTiming, ...]
    words: tuple[alignment.AlignedWord, ...]
    chunks: tuple[captions.Chunk, ...]
    duration: float
    width: int
    height: int
    fps: int


class Renderer(Protocol):
    def __call__(self, render: RenderPlan, silent_video: Path) -> None:
        """Write a silent MP4 of ``render.duration`` seconds at ``render.width`` x ``render.height``."""


@dataclass(frozen=True)
class KahaniOutputs:
    directory: Path
    final: Path
    content_package: Path
    thumbnail: Path
    audio_provenance: Path
    timeline: Path
    report: dict


class KahaniError(ValueError):
    pass


def kokoro_hindi_tts(model_path: Path, voices_path: Path, speed: float | None = None, *, hindi_pronunciation: bool = False) -> Tts:
    """Local Kokoro (Hindi voices hf_alpha, hf_beta, hm_omega, hm_psi). Loaded lazily; the engine is shared (media/voice.py)."""
    from tubeforge.media import voice as shared_voice

    return shared_voice.kokoro_tts(
        model_path, voices_path, speed=speed if speed is not None else delivery_module.current().voice_speed, lang="hi",
        hindi_pronunciation=hindi_pronunciation,
    )


# ───────────────────────────── beat cues (reel delivery) ─────────────────
BEAT_CUES = {"flash": "impact-bass-1", "raise_sword": "impact-bass-2", "cannon_fire": "impact-bass-1", "rear": "impact-bass-2",
             "dissolve": "whoosh-cinematic", "petals": "sparkle", "unroll_scroll": "whoosh-short"}   # no chime on place labels: it rang too often
BEAT_CUE_PEAK = 0.15
BEAT_CUE_MIN_GAP_S = 1.2


def _sfx_license(name: str) -> dict:
    from tubeforge.rendering.shorts import sfx

    return sfx.license_info(name)


def beat_cue_events(plan: KahaniPlan, timings: list[SceneTiming], words, *, last_s: float) -> list[dict]:
    """The sound cue for each beat that has one, at the word it fires on; a whoosh opens each journey scene. Quiet by design: at most one
    cue every 1.2 s, none after ``last_s`` (the closing silence and boom belong to the delivery)."""
    events: list[dict] = []
    for timing, scene in zip(timings, plan.scenes):
        window = [w for w in words if timing.start - 0.05 <= w.start < timing.end]
        if scene.template == "journey":
            events.append({"at_seconds": round(timing.start + 0.2, 3), "cue": "whoosh-cinematic", "reason": "journey scene"})
        for beat in scene.beats:
            cue = BEAT_CUES.get(beat.action)
            if cue is None:
                continue
            target = normalize(beat.at_word)
            hit = next((w for w in window if target and (target in normalize(w.word) or normalize(w.word) in target)), None)
            events.append({"at_seconds": round(hit.start if hit else timing.start + 0.6, 3), "cue": cue, "reason": f"{beat.action} beat"})
    kept: list[dict] = []
    for event in sorted(events, key=lambda e: e["at_seconds"]):
        if event["at_seconds"] <= last_s and (not kept or event["at_seconds"] - kept[-1]["at_seconds"] >= BEAT_CUE_MIN_GAP_S):
            kept.append(event)
    return kept


def place_beat_cues(events: list[dict], voice: np.ndarray, *, ffmpeg: str, cancelled: Callable[[], bool]) -> np.ndarray:
    """A stem the length of the voice with each cue placed, eased down while the voice speaks."""
    from tubeforge.rendering.shorts import sfx

    effects = np.zeros(len(voice), np.float32)
    deadline = time.monotonic() + 120
    for event in events:
        cue = sfx.load(event["cue"], SR, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled)
        sfx.place(effects, cue, round(event["at_seconds"] * SR) - round(0.03 * SR), peak=BEAT_CUE_PEAK)
    return (effects * mastering.duck_gain(voice, SR, depth_db=6.0)).astype(np.float32)


def synthesize(plan: KahaniPlan, tts: Tts, *, ffmpeg: str, cancelled: Callable[[], bool], line_gap: float = LINE_GAP_S,
               scene_gap: float = SCENE_GAP_S, max_pause: float | None = None) -> tuple[np.ndarray, list[alignment.LineSpan]]:
    """One shared speech pass per scene (``media.speech``: chunks of 100-200 tokens, never a lone fragment); lines are placed with
    fixed gaps so every line's start and end are exact."""
    from tubeforge.rendering.shorts.encode import RenderCancelled

    speaker = speech.Speaker(tts, rate=SR, lang="hi",
                             resample=lambda x, a, b: mastering.resample_soxr(x, a, b, ffmpeg=ffmpeg, cancelled=cancelled),
                             cancelled=cancelled, cancel_error=RenderCancelled, max_pause=max_pause)
    clips: list[tuple[int, str, np.ndarray]] = []
    for scene_index, scene in enumerate(plan.scenes):
        try:
            for clip in speaker.say(scene.narration, plan.voice):
                clips.append((scene_index, clip.text, clip.samples))
        except speech.SpeechError as error:
            raise KahaniError(f"{error} (scene {scene_index + 1})") from error
    total = LEAD_S + sum(len(c) / SR for _, _, c in clips) + max(line_gap, scene_gap) * len(clips) + TAIL_S
    voice = np.zeros(int(total * SR) + SR, dtype=np.float32)
    spans: list[alignment.LineSpan] = []
    cursor, previous_scene = LEAD_S, None
    for scene_index, sentence, clip in clips:
        if previous_scene is not None:
            cursor += scene_gap if scene_index != previous_scene else line_gap
        start = int(cursor * SR)
        voice[start:start + len(clip)] += clip
        spans.append(alignment.LineSpan(sentence, round(cursor, 3), round(cursor + len(clip) / SR, 3), scene_index))
        cursor += len(clip) / SR
        previous_scene = scene_index
    duration = cursor + TAIL_S
    return voice[: int(duration * SR)], spans


def scene_timings(spans: list[alignment.LineSpan], duration: float, scene_count: int) -> tuple[SceneTiming, ...]:
    first = {s.scene: s.start for s in reversed(spans)}
    last = {s.scene: s.end for s in spans}
    starts = [0.0] + [max(first[i] - SCENE_LEAD_S, 0.0) for i in range(1, scene_count)]
    ends = starts[1:] + [duration]
    return tuple(SceneTiming(i, starts[i], ends[i], first[i], last[i]) for i in range(scene_count))


def caption_words(result: alignment.AlignmentResult, plan: KahaniPlan) -> list[captions.CaptionWord]:
    marked = [{normalize(w) for w in scene.highlight_words} for scene in plan.scenes]
    out = []
    for word in result.words:
        core = normalize(word.word).strip(",.;:!?।॥…-–—\"'“”‘’()[]")
        out.append(captions.CaptionWord(word.word, word.start, word.end, core in marked[word.scene], word.scene))
    return out


# ───────────────────────────── stub renderer (labelled boxes) ─────────────────────────────
def stub_renderer(render: RenderPlan, silent_video: Path, *, ffmpeg: str = "ffmpeg") -> None:
    """Draws one coloured panel per scene with its template and setting (ASCII). Stands in until the T8 templates exist."""
    font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    palette = ["0x2b2f4a", "0x4a2b2b", "0x2b4a3a", "0x4a432b", "0x3a2b4a", "0x2b3f4a", "0x4a2b43", "0x3a4a2b"]
    size = max(18, render.width // 14)
    filters = []
    for scene, timing in zip(render.plan.scenes, render.scenes):
        window = f"between(t\\,{timing.start:.3f}\\,{timing.end:.3f})"
        label = f"scene {timing.index + 1} - {scene.template} - {scene.setting.place} {scene.setting.time_of_day}".replace(":", " ")
        filters.append(f"drawbox=x=0:y=0:w=iw:h=ih:color={palette[timing.index % len(palette)]}@1:t=fill:enable='{window}'")
        text = f"drawtext=text='{label}':x=(w-text_w)/2:y=h*0.4:fontsize={size}:fontcolor=white:enable='{window}'"
        if font.is_file():
            text += f":fontfile={font}"
        filters.append(text)
    command = [ffmpeg, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=black:s={render.width}x{render.height}:r={render.fps}:d={render.duration:.3f}",
               "-vf", ",".join(filters), "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(silent_video)]
    result = subprocess.run(command, capture_output=True, text=True, check=False, timeout=600)
    if result.returncode:
        raise KahaniError(f"stub render failed: {result.stderr.strip()[-300:]}")


def package_metadata(plan: KahaniPlan, sources: list[dict]) -> tuple[dict, dict]:
    """Title options, a description with the disclosure and sources, tags and a thumbnail brief: what QA and publishing read."""
    question = writer.sentences(plan.scenes[0].narration)[0]
    title_options = [plan.title] + ([question] if question != plan.title and len(question) <= 100 else [])
    description = "\n\n".join(part for part in [
        question,
        f"{plan.series_name}, part {plan.part}" if plan.series_name else "",
        "Retelling notes: " + "; ".join(plan.sources),
        DISCLOSURE_TEXT,
        "Sources:\n" + "\n".join(f"- {src.get('title') or src['source_id']} ({src['url']})" for src in sources),
    ] if part).replace("<", "").replace(">", "")
    return ({"title_options": title_options, "description": description[:4900], "tags": [t for t in [plan.series_name] if t][:15]},
            {"text_options": [" ".join(plan.title.split()[:3])]})


def build_content_package(plan: KahaniPlan, sources: list[dict]) -> dict:
    """Build the exact package that can be reviewed before any rendering."""
    metadata, thumbnail_brief = package_metadata(plan, sources)
    return {
        "schema_version": 1, "profile": PROFILE, "title": plan.title,
        "metadata": metadata, "thumbnail_brief": thumbnail_brief,
        "script_sections": [{"scene_id": f"scene-{i + 1}", "narration": scene.narration, "template": scene.template, "source_ids": scene.source_ids}
                            for i, scene in enumerate(plan.scenes)],
        "reference_short": {"scenes": [{"scene_id": f"scene-{i + 1}", "vo": scene.narration, "source_ids": scene.source_ids, "template": scene.template}
                                       for i, scene in enumerate(plan.scenes)]},
        "request": {"sources": sources, "language": "hi", "series": plan.series_name, "part": plan.part},
        "kahani_plan": plan.model_dump(mode="json"), "retelling_notes": plan.sources,
        "virality": virality.score_plan(plan).as_dict(),
    }


# ───────────────────────────── the run ─────────────────────────────
def _music_bed(selection: MusicSelection, count: int, title: str, *, ffmpeg: str, cancelled):
    if selection.kind == 'track':
        record = selection.record
        if record is None:
            raise KahaniError('selected music has no catalogue identity')
        track_path = Path(record.path)
        def require_selected_track():
            if not track_path.is_file() or file_hash(track_path) != record.checksum_sha256:
                raise KahaniError('selected music changed or is unavailable')
        require_selected_track()
        from tubeforge.core import runtime_settings
        timeout = runtime_settings.shared().value('kahani.music_decode_timeout_seconds', 60)
        bed = load_track_bed(track_path, count, ffmpeg=ffmpeg,
                             deadline=time.monotonic() + timeout, cancelled=cancelled)
        require_selected_track()
        music = {'mode':'track', 'source_path':record.path, 'source_sha256':record.checksum_sha256}
        music_license = {**record.model_dump(mode='json', exclude={'path'}), 'asset':'music', **music}
    elif selection.kind == 'silence':
        bed, music = np.zeros(count, dtype=np.float32), {'mode':'silence'}
        music_license = {'asset':'music', 'mode':'silence', 'note':'no music bed was selected'}
    elif selection.kind == 'synthesized':
        bed, music = synth_music(count, title)
        music_license = {'asset':'music', 'mode':'synthesized', 'note':'original synthesized signals, no sampled recording — no external licence applies'}
    else:
        raise KahaniError('unsupported music selection')
    return bed, music, music_license


def produce(
    plan: KahaniPlan,
    out: Path,
    *,
    sources: list[dict],
    tts: Tts,
    renderer: Renderer,
    aligner: alignment.LineAligner | None = None,
    width: int = 1080,
    height: int = 1920,
    fps: int = 30,
    ffmpeg: str = "ffmpeg",
    cancelled: Callable[[], bool] = lambda: False,
    alignment_budget_seconds: float = 600.0,
    voice_model_name: str = "kokoro-v1.0",
    watermark=None,   # a tubeforge.media.watermark.Watermark chosen for this video in Studio, or None
    voice_profile: str | None = None,
    music_selection: MusicSelection | None = None,
    audio_delivery: str | None = None,   # 'reel' or 'standard' for this Short; None follows Settings
) -> KahaniOutputs:
    from tubeforge.rendering.shorts.encode import RenderCancelled

    def check_cancelled():
        if cancelled():
            raise RenderCancelled("Kahani production cancelled or worker ownership lost")

    check_cancelled()
    known = {s["source_id"] for s in sources}
    unknown = sorted({sid for scene in plan.scenes for sid in scene.source_ids} - known)
    if unknown:
        raise KahaniError(f"scenes cite sources that were not supplied: {unknown}")
    started = time.monotonic()
    out.mkdir(parents=True, exist_ok=True)
    mix_dir = out / "reference" / "mix"
    mix_dir.mkdir(parents=True, exist_ok=True)

    style = delivery_module.named(audio_delivery)   # this video's choice, else the operator's default on /settings, read once per Short
    voice, spans = synthesize(plan, tts, ffmpeg=ffmpeg, cancelled=cancelled, line_gap=style.line_gap_s, scene_gap=style.scene_gap_s, max_pause=style.max_pause_s)
    duration = len(voice) / SR
    if not MIN_SECONDS <= duration <= MAX_SECONDS:
        raise KahaniError(f"the Short would be {duration:.1f} s; it must be {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f} s")
    audio_16k = mastering.resample_soxr(voice, SR, 16_000, ffmpeg=ffmpeg, cancelled=cancelled)
    aligned = alignment.align_lines(None, spans, aligner=aligner, audio_16k=audio_16k, budget_seconds=alignment_budget_seconds,
                                    cancelled=cancelled, model_name=getattr(aligner, "model_name", None))
    words = caption_words(aligned, plan)
    chunks = captions.build_chunks(words)
    video_duration = duration + style.tail_extra_s   # the picture runs through the closing silence and boom
    timings = scene_timings(spans, video_duration, len(plan.scenes))

    emphasis_record = None
    if style.emphasis and not getattr(tts, "google_sentences", 0):   # a Google voice already stresses by meaning; do not stress twice
        # stress the question word and the writer's highlight words (the gold words in the captions) where the timing is precise; nothing moves in time
        from tubeforge.core import runtime_settings
        stressed = emphasis.scaled(emphasis.pick_targets(words, [w.source for w in aligned.words]), int(runtime_settings.shared().value("kahani.emphasis_strength", 100)))
        if stressed:
            before = [emphasis.measure(voice, SR, t.start, t.end) for t in stressed]
            voice = emphasis.apply(voice, SR, stressed, ffmpeg=ffmpeg, cancelled=cancelled)
            after = [emphasis.measure(voice, SR, t.start, t.end) for t in stressed]
            emphasis_record = {"method": "pitch lift (rubberband, formants preserved) and level lift on key words; no change in timing",
                               "words": [{**t.as_dict(), "before": b, "after": a, "effect": emphasis.effect(b, a)} for t, b, a in zip(stressed, before, after)]}

    check_cancelled()
    selection = music_selection or MusicSelection('synthesized')
    if style.drone and selection.kind == 'synthesized':
        bed, music = delivery_module.drone_bed(len(voice), SR), {"mode": "synthesized", "mood": "reel-drone", "key": "D"}
        music_license = {"asset": "music", "mode": "synthesized", "note": "original synthesized signals, no sampled recording — no external licence applies"}
    else:
        bed, music, music_license = _music_bed(selection, len(voice), plan.title, ffmpeg=ffmpeg, cancelled=cancelled)
    mixed = narration.narration_mix(voice, SR, bed, ffmpeg=ffmpeg, cancelled=cancelled, bed_below_voice_db=style.bed_below_voice_db)
    polished, placed, bed_info, mix = mixed.voice, mixed.bed, mixed.info, mixed.mix
    cue_events: list[dict] = []
    effects = np.zeros(len(voice), np.float32)
    if style.beat_cues:
        cue_events = beat_cue_events(plan, timings, words, last_s=duration - 1.0)
        effects = place_beat_cues(cue_events, polished, ffmpeg=ffmpeg, cancelled=cancelled)
    closing_at = None
    if style.closing_boom:
        # the bed fades out inside the voice tail, true silence follows, then one deep hit (measured on the reference reel)
        faded = delivery_module.fade_bed_tail(placed, SR, TAIL_S, style.bed_fade_s)
        mix = np.concatenate([(polished + faded + effects).astype(np.float32), delivery_module.closing(SR, style.closing_silence_s)])
        closing_at = round(duration + style.closing_silence_s, 3)
    elif cue_events:
        mix = (mix + effects).astype(np.float32)
    raw, mix_wav = mix_dir / "mix-raw.wav", mix_dir / "mix.wav"
    sf.write(raw, mix, SR, subtype="FLOAT")
    sf.write(mix_dir / "voice.wav", polished, SR, subtype="FLOAT")
    mastered = mastering.master_two_pass(raw, mix_wav, ffmpeg=ffmpeg, rate=SR, cancelled=cancelled)

    check_cancelled()
    silent = out / "silent.mp4"
    renderer(RenderPlan(plan, timings, tuple(aligned.words), tuple(chunks), video_duration, width, height, fps), silent)
    mark = watermark
    if mark is not None:
        marked = out / "silent-marked.mp4"
        watermark_module.apply(silent, marked, mark, windows=[(t.start, t.end) for t in timings], ffmpeg=ffmpeg, cancelled=cancelled)
        marked.replace(silent)
    check_cancelled()
    final = out / "final.mp4"
    try:
        finish.mux(silent, mix_wav, final, ffmpeg=ffmpeg, cancelled=cancelled)
    except FileNotFoundError as error:
        raise KahaniError(str(error)) from error
    silent.unlink(missing_ok=True)
    encoded = finish.encoded_loudness(final, ffmpeg=ffmpeg, cancelled=cancelled)
    if not finish.within_shorts_gate(encoded):
        raise KahaniError(f"the encoded audio is outside the Shorts loudness gate: {encoded['input_i']:.2f} LUFS, {encoded['input_tp']:.2f} dBTP")
    thumbnail = out / "thumbnail.jpg"
    check_cancelled()
    try:
        from tubeforge.pipeline import thumbnail as thumbnail_picker
        hero = thumbnail_picker.best_time(ffmpeg, final, video_duration)
        finish.title_thumbnail(final, thumbnail, plan.title, at_seconds=hero, ffmpeg=ffmpeg, cancelled=cancelled)
    except FileNotFoundError as error:
        raise KahaniError(str(error)) from error

    check_cancelled()
    timeline = out / "timeline.json"
    timeline.write_text(json.dumps({
        "fps": fps, "duration": round(video_duration, 3), "alignment": {"method": aligned.method, "model": aligned.model, "fallback_reasons": list(aligned.fallback_reasons)},
        "scenes": [{"id": t.index + 1, "start": round(t.start, 3), "end": round(t.end, 3), "voiceStart": t.voice_start, "voiceEnd": t.voice_end} for t in timings],
        "words": [{"word": w.word, "start": w.start, "end": w.end, "hl": w.hl, "scene": w.scene + 1} for w in words],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "captions.html").write_text(f"<style>{captions.font_face_css()}\n{captions.CAPTION_CSS}</style>\n{captions.caption_track_html(chunks)}\n", encoding="utf-8")

    package = build_content_package(plan, sources)
    content_package = out / "content_package.json"
    content_package.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")

    health = audio_health.scan_wav(mix_dir / "voice.wav", scene_starts=tuple(t.voice_start for t in timings))
    kokoro_license = {"asset": "voice", "provider": "kokoro", "model": voice_model_name, "voice_id": plan.voice,
                      "note": "Kokoro-82M (Apache-2.0) run locally; synthetic narration, disclose as such"}
    license_entries = getattr(tts, "license_entries", None)
    voice_licenses = license_entries(kokoro_license) if callable(license_entries) else [kokoro_license]
    provenance = {
        "narration_health": health, "music_under_speech": audio_health.music_under_speech(polished, placed, SR),
        "sfx_enabled": bool(closing_at or cue_events),
        "sound_effects": [*cue_events, *([{"cue": "closing-boom", "at_seconds": closing_at, "synthesized": True}] if closing_at else [])],
        "delivery": style.name,
        **({"emphasis": emphasis_record} if emphasis_record else {}),
        **({"voice": tts.summary()} if callable(getattr(tts, "summary", None)) else {}),
        "audio_licenses": [
            music_license,
            *([{"asset": "sfx:closing-boom", "mode": "synthesized", "note": "original synthesized signal, no sampled recording — no external licence applies"}] if closing_at else []),
            *[{"asset": f"sfx:{name}", "mode": "licensed", **_sfx_license(name)} for name in sorted({e["cue"] for e in cue_events})],
            *voice_licenses,
        ],
        "music": music, "mix_chain": {"voice": mastering.VOICE_POLISH, "music_carve": mastering.MUSIC_CARVE, **bed_info},
        "input_measurement": mastered["input_measurement"], "mastered_measurement": mastered["mastered_measurement"], "mastering": mastered["mastering"],
        "mix_sha256": hashlib.sha256(mix_wav.read_bytes()).hexdigest(),
    }
    if voice_profile is not None:
        provenance["voice_profile"] = voice_profile
    audio_provenance = mix_dir / "audio-provenance.json"
    audio_provenance.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    raw.unlink(missing_ok=True)

    (out / "quality_report.json").write_text(json.dumps({"reference_qa": {"loudness": {k: round(float(v), 3) for k, v in encoded.items()}}}, indent=2) + "\n", encoding="utf-8")
    check_cancelled()
    report = {"duration_s": round(video_duration, 2), "delivery": style.name, "words": len(words), "chunks": len(chunks), "alignment": aligned.method,
              "fallback_reasons": list(aligned.fallback_reasons), "lufs": round(float(encoded["input_i"]), 2),
              "true_peak_db": round(float(encoded["input_tp"]), 2), "seconds": round(time.monotonic() - started, 1)}
    return KahaniOutputs(out, final, content_package, thumbnail, audio_provenance, timeline, report)
