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

from tubeforge.providers.content import kahani as writer
from tubeforge.rendering.kahani import alignment, captions, mastering
from tubeforge.rendering.kahani.schema import KahaniPlan, narration_words, normalize
from tubeforge.rendering.shorts.audio import synth_music

SR = 48_000
LEAD_S = 0.5
LINE_GAP_S = 0.30
SCENE_GAP_S = 0.55
TAIL_S = 1.2
SCENE_LEAD_S = 0.45
MIN_SECONDS, MAX_SECONDS = 30.0, 61.0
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


def kokoro_hindi_tts(model_path: Path, voices_path: Path) -> Tts:
    """Local Kokoro (Hindi voices hf_alpha, hf_beta, hm_omega, hm_psi). Loaded lazily, one engine per call chain."""
    from kokoro_onnx import Kokoro

    engine = Kokoro(str(model_path), str(voices_path))

    def speak(text: str, voice: str) -> tuple[np.ndarray, int]:
        samples, rate = engine.create(text, voice=voice, speed=1.08, lang="hi")
        return np.asarray(samples, dtype=np.float32), int(rate)

    return speak


def _trim(samples: np.ndarray, rate: int, threshold: float = 0.012) -> np.ndarray:
    voiced = np.where(np.abs(samples) > threshold)[0]
    if not len(voiced):
        return samples
    return samples[max(voiced[0] - int(0.02 * rate), 0): voiced[-1] + int(0.05 * rate)]


def synthesize(plan: KahaniPlan, tts: Tts, *, ffmpeg: str, cancelled: Callable[[], bool]) -> tuple[np.ndarray, list[alignment.LineSpan]]:
    """One TTS pass per sentence; sentences are placed with fixed gaps so every line's start and end are exact."""
    clips: list[tuple[int, str, np.ndarray]] = []
    for scene_index, scene in enumerate(plan.scenes):
        for sentence in writer.sentences(scene.narration):
            if cancelled():
                raise KahaniError("cancelled during voice synthesis")
            samples, rate = tts(sentence, plan.voice)
            clip = _trim(mastering.resample_soxr(np.asarray(samples, dtype=np.float32), rate, SR, ffmpeg=ffmpeg), SR)
            if len(clip) < SR // 5:
                raise KahaniError(f"the voice returned almost no audio for scene {scene_index + 1}: {sentence[:30]!r}")
            clips.append((scene_index, sentence, clip))
    total = LEAD_S + sum(len(c) / SR for _, _, c in clips) + LINE_GAP_S * len(clips) + SCENE_GAP_S * len(plan.scenes) + TAIL_S
    voice = np.zeros(int(total * SR) + SR, dtype=np.float32)
    spans: list[alignment.LineSpan] = []
    cursor, previous_scene = LEAD_S, None
    for scene_index, sentence, clip in clips:
        if previous_scene is not None:
            cursor += SCENE_GAP_S if scene_index != previous_scene else LINE_GAP_S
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


# ───────────────────────────── the run ─────────────────────────────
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
) -> KahaniOutputs:
    known = {s["source_id"] for s in sources}
    unknown = sorted({sid for scene in plan.scenes for sid in scene.source_ids} - known)
    if unknown:
        raise KahaniError(f"scenes cite sources that were not supplied: {unknown}")
    started = time.monotonic()
    out.mkdir(parents=True, exist_ok=True)
    mix_dir = out / "reference" / "mix"
    mix_dir.mkdir(parents=True, exist_ok=True)

    voice, spans = synthesize(plan, tts, ffmpeg=ffmpeg, cancelled=cancelled)
    duration = len(voice) / SR
    if not MIN_SECONDS <= duration <= MAX_SECONDS:
        raise KahaniError(f"the Short would be {duration:.1f} s; it must be {MIN_SECONDS:.0f}-{MAX_SECONDS:.0f} s")
    audio_16k = mastering.resample_soxr(voice, SR, 16_000, ffmpeg=ffmpeg)
    aligned = alignment.align_lines(None, spans, aligner=aligner, audio_16k=audio_16k, budget_seconds=alignment_budget_seconds,
                                    cancelled=cancelled, model_name=getattr(aligner, "model_name", None))
    words = caption_words(aligned, plan)
    chunks = captions.build_chunks(words)
    timings = scene_timings(spans, duration, len(plan.scenes))

    bed, music = synth_music(len(voice), plan.title)
    mix, bed_info = mastering.mix_clear(voice, bed, None, SR, ffmpeg=ffmpeg)
    raw, mix_wav = mix_dir / "mix-raw.wav", mix_dir / "mix.wav"
    sf.write(raw, mix, SR, subtype="FLOAT")
    sf.write(mix_dir / "voice.wav", voice, SR, subtype="FLOAT")
    mastered = mastering.master_two_pass(raw, mix_wav, ffmpeg=ffmpeg, rate=SR)

    silent = out / "silent.mp4"
    renderer(RenderPlan(plan, timings, tuple(aligned.words), tuple(chunks), duration, width, height, fps), silent)
    final = out / "final.mp4"
    mux = subprocess.run([ffmpeg, "-y", "-v", "error", "-i", str(silent), "-i", str(mix_wav), "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                          "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", str(final)], capture_output=True, text=True, check=False)
    if mux.returncode or not final.is_file():
        raise KahaniError(f"muxing failed: {mux.stderr.strip()[-300:]}")
    silent.unlink(missing_ok=True)
    thumbnail = out / "thumbnail.jpg"
    subprocess.run([ffmpeg, "-y", "-v", "error", "-ss", "1.0", "-i", str(final), "-frames:v", "1", "-q:v", "3", str(thumbnail)], capture_output=True, check=False)
    if not thumbnail.is_file():
        raise KahaniError("could not make the thumbnail")

    timeline = out / "timeline.json"
    timeline.write_text(json.dumps({
        "fps": fps, "duration": round(duration, 3), "alignment": {"method": aligned.method, "model": aligned.model, "fallback_reasons": list(aligned.fallback_reasons)},
        "scenes": [{"id": t.index + 1, "start": round(t.start, 3), "end": round(t.end, 3), "voiceStart": t.voice_start, "voiceEnd": t.voice_end} for t in timings],
        "words": [{"word": w.word, "start": w.start, "end": w.end, "hl": w.hl, "scene": w.scene + 1} for w in words],
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "captions.html").write_text(f"<style>{captions.font_face_css()}\n{captions.CAPTION_CSS}</style>\n{captions.caption_track_html(chunks)}\n", encoding="utf-8")

    package = {
        "schema_version": 1, "profile": PROFILE, "title": plan.title,
        "script_sections": [{"scene_id": f"scene-{i + 1}", "narration": scene.narration, "template": scene.template, "source_ids": scene.source_ids}
                            for i, scene in enumerate(plan.scenes)],
        "reference_short": {"scenes": [{"scene_id": f"scene-{i + 1}", "vo": scene.narration, "source_ids": scene.source_ids, "template": scene.template}
                                       for i, scene in enumerate(plan.scenes)]},
        "request": {"sources": sources, "language": "hi", "series": plan.series_name, "part": plan.part},
        "kahani_plan": plan.model_dump(mode="json"), "retelling_notes": plan.sources,
    }
    content_package = out / "content_package.json"
    content_package.write_text(json.dumps(package, ensure_ascii=False, indent=2), encoding="utf-8")

    provenance = {
        "audio_licenses": [
            {"asset": "music", "mode": "synthesized", "note": "original synthesized signals, no sampled recording — no external licence applies"},
            {"asset": "voice", "provider": "kokoro", "model": voice_model_name, "voice_id": plan.voice,
             "note": "Kokoro-82M (Apache-2.0) run locally; synthetic narration, disclose as such"},
        ],
        "music": music, "mix_chain": {"voice": mastering.VOICE_POLISH, "music_carve": mastering.MUSIC_CARVE, **bed_info},
        "input_measurement": mastered["input_measurement"], "mastered_measurement": mastered["mastered_measurement"], "mastering": mastered["mastering"],
        "mix_sha256": hashlib.sha256(mix_wav.read_bytes()).hexdigest(),
    }
    audio_provenance = mix_dir / "audio-provenance.json"
    audio_provenance.write_text(json.dumps(provenance, indent=2) + "\n", encoding="utf-8")
    raw.unlink(missing_ok=True)

    report = {"duration_s": round(duration, 2), "words": len(words), "chunks": len(chunks), "alignment": aligned.method,
              "fallback_reasons": list(aligned.fallback_reasons), "lufs": mastered["mastered_measurement"]["input_i"],
              "true_peak_db": mastered["mastered_measurement"]["input_tp"], "seconds": round(time.monotonic() - started, 1)}
    return KahaniOutputs(out, final, content_package, thumbnail, audio_provenance, timeline, report)
