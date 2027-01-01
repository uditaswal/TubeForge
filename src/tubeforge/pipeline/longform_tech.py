"""Long-form 16:9 tech explainer producer (ProtoTech). Guide: ``docs/longform-tech.md``. Entry: ``scripts/longform_tech/make.py``.

A ``script.lf`` (chapters, beats, scene kind + JSON parameters, narration with pause markers) becomes a finished 1920x1080 film.
Reuses the shared spine: Chirp 3 HD voice (``providers.voice.google_tts``: cached, capped, ledgered), Whisper word alignment
(``media.word_timing``), voice polish + carved/ducked bed (``media.mix``), two-pass master (``media.mastering``), mux and loudness
(``media.finish``), Codex art through the image catalogue (``pipeline.tech_short.draw_art`` path). Only the picture is its own:
the scene kit ``rendering/tech/longform_kit.html`` driven frame by frame by ``rendering/tech/frames.py``.

Every stage writes files and skips work whose outputs exist, so a re-run after a failure repeats nothing paid.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

FPS = 30
PAUSES = {"pause short": 0.35, "pause": 0.7, "pause long": 1.2}
BEAT_GAP, CHAPTER_GAP, LEAD, TAIL = 0.45, 1.0, 0.6, 3.0
MAX_CHUNK_WORDS = 55                    # keeps every request (and every alignment clip) well under 30 s
SFX_PEAK = {"default": 0.22, "shred": 0.14, "fizz": 0.16, "whoosh": 0.18, "tick": 0.12, "key": 0.14, "click": 0.16, "sms": 0.28,
            "alert": 0.24, "soft": 0.18}
SFX_MAX_SECONDS = {"shred": 1.3, "whoosh": 1.6, "fizz": 2.0}
_PAUSE = re.compile(r"\[(pause short|pause long|pause)\]")


class LongformError(ValueError):
    pass


@dataclass
class Beat:
    index: int
    chapter: str
    chapter_title: str
    kind: str
    params: dict
    chunks: list[tuple[str, float]] = field(default_factory=list)      # (text, silence after it in seconds)
    paragraphs: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return " ".join(t for t, _ in self.chunks)


def parse_script(path: Path) -> list[Beat]:
    beats: list[Beat] = []
    chapter, title, raw = "", "", ""
    current: Beat | None = None

    def close() -> None:
        nonlocal raw
        if current is not None:
            current.chunks = split_chunks(raw)
            current.paragraphs = [" ".join(p.split()) for p in re.split(r"\n\s*\n", raw) if p.strip()]
            if not current.chunks:
                raise LongformError(f"beat {current.index} ({current.kind}) has no narration")
        raw = ""

    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.startswith("## "):
            close()
            current = None
            chapter, _, title = (x.strip() for x in line[3:].partition("|"))
            continue
        if line.startswith("#"):
            continue
        if line.startswith("@"):
            close()
            kind, _, js = line[1:].partition(" ")
            try:
                params = json.loads(js) if js.strip() else {}
            except json.JSONDecodeError as error:
                raise LongformError(f"line {number}: bad JSON for @{kind}: {error}") from error
            if not isinstance(params, dict):
                raise LongformError(f"line {number}: @{kind} parameters must be a JSON object")
            current = Beat(len(beats), chapter, title, kind.strip(), params)
            beats.append(current)
            continue
        if current is not None:
            raw += line.strip() + "\n"
    close()
    return beats


def split_chunks(raw: str) -> list[tuple[str, float]]:
    """Narration -> voice requests. Pause markers become silences; long stretches split at sentence ends (tiny 0.12 s seam)."""
    out: list[tuple[str, float]] = []
    parts = _PAUSE.split(raw)
    for i in range(0, len(parts), 2):
        text = " ".join(parts[i].split())
        pause = PAUSES[parts[i + 1]] if i + 1 < len(parts) else 0.0
        if not text:
            if out and pause:
                out[-1] = (out[-1][0], out[-1][1] + pause)
            continue
        sentences = re.split(r"(?<=[.?!])\s+", text)
        group: list[str] = []
        for sentence in sentences:
            if group and len(" ".join(group + [sentence]).split()) > MAX_CHUNK_WORDS:
                out.append((" ".join(group), 0.12))
                group = []
            group.append(sentence)
        out.append((" ".join(group), pause))
    return out


def spoken_text(beats: list[Beat]) -> str:
    return "\n".join(b.text for b in beats)


# ───────────────────────────── voice ─────────────────────────────

def read_wav(path: Path) -> tuple[np.ndarray, int]:
    import soundfile as sf
    x, rate = sf.read(str(path), dtype="float32", always_2d=True)
    return x.mean(1), rate


def trim(x: np.ndarray, rate: int, threshold: float = 0.008) -> np.ndarray:
    idx = np.nonzero(np.abs(x) > threshold)[0]
    if not len(idx):
        return x
    return x[max(0, idx[0] - int(0.04 * rate)): idx[-1] + int(0.10 * rate)]


def synthesize(beats: list[Beat], spec: dict, work: Path, *, client=None, log=print) -> list[dict]:
    """Synthesize narration chunks via Chirp 3 HD or Vertex Gemini TTS; cached per chunk and writes voice-metrics.json."""
    folder = work / "voice"
    folder.mkdir(parents=True, exist_ok=True)
    engine = str(spec.get("voice_engine") or "chirp").lower()
    if engine == "kokoro":
        return _synthesize_kokoro(beats, spec, folder, log=log)
    if client is None:
        from tubeforge.providers.voice import google_tts as g
        client = g.GoogleTtsClient(g.default_root())
    records, billed, in_tok, out_tok, cache_hits, audio_s = [], 0, 0, 0, 0, 0.0
    used_model = spec.get("voice_model") or ("gemini-2.5-flash-tts" if engine == "gemini" else "chirp3-hd")
    used_provider = "vertex-gemini-tts" if engine == "gemini" else "google-cloud-tts"
    fallback_count = 0
    for beat in beats:
        for k, (text, pause) in enumerate(beat.chunks):
            if engine == "gemini":
                try:
                    result = client.synthesize_vertex_gemini(
                        text,
                        voice=spec["voice"],
                        language_code=spec["language"],
                        model=spec.get("voice_model") or "gemini-2.5-flash-tts",
                        style_prompt=spec.get("voice_prompt") or "",
                    )
                except Exception as exc:
                    if spec.get("voice_fallback") == "chirp":
                        fallback_count += 1
                        log(f"voice: gemini chunk b{beat.index:03d}_{k} failed ({exc}); falling back to chirp3-hd")
                        result = client.synthesize_chirp(
                            text,
                            voice=spec.get("chirp_voice") or spec["voice"],
                            language_code=spec["language"],
                            speaking_rate=spec.get("speaking_rate", 1.0),
                        )
                    else:
                        raise
            else:
                result = client.synthesize_chirp(
                    text,
                    voice=spec["voice"],
                    language_code=spec["language"],
                    speaking_rate=spec.get("speaking_rate", 1.0),
                )
            path = folder / f"b{beat.index:03d}_{k}.wav"
            path.write_bytes(result.audio if hasattr(result, "audio") else result.wav)
            billed += getattr(result, "characters", 0) or 0
            in_tok += getattr(result, "input_tokens", 0) or 0
            out_tok += getattr(result, "output_tokens", 0) or 0
            audio_s += float(getattr(result, "audio_seconds", 0.0) or 0.0)
            if getattr(result, "cached", False):
                cache_hits += 1
            records.append({"beat": beat.index, "chunk": k, "text": text, "pause": pause, "wav": path.name})
    metrics = {
        "engine": engine,
        "provider": used_provider,
        "model": used_model,
        "chunks": len(records),
        "characters": billed,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cache_hits": cache_hits,
        "audio_seconds": round(audio_s, 2),
        "fallback_count": fallback_count,
    }
    (work / "voice-metrics.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    if engine == "gemini":
        log(f"voice: {len(records)} chunks ({used_model}), {in_tok} in / {out_tok} out tokens, {cache_hits} cached")
    else:
        log(f"voice: {len(records)} chunks, {billed} characters billed this run ({cache_hits} cached)")
    return records


def _synthesize_kokoro(beats: list[Beat], spec: dict, folder: Path, *, tts=None, log=print) -> list[dict]:
    """Free local stand-in for Chirp (``voice_engine: kokoro``): same chunks and pauses, so a later Chirp run only swaps the voice."""
    import soundfile as sf
    if tts is None:
        from tubeforge.media import voice as shared_voice
        models = Path(spec.get("kokoro_models", "models"))
        tts = shared_voice.kokoro_tts(models / "kokoro-v1.0.int8.onnx", models / "voices-v1.0.bin", speed=float(spec.get("kokoro_speed", 1.0)))
    name = spec.get("kokoro_voice", "am_michael")
    records = []
    for beat in beats:
        for k, (text, pause) in enumerate(beat.chunks):
            path = folder / f"b{beat.index:03d}_{k}.wav"
            if not path.exists():
                samples, rate = tts(text, name)
                sf.write(str(path), samples, rate, subtype="PCM_16")
            records.append({"beat": beat.index, "chunk": k, "text": text, "pause": pause, "wav": path.name})
    log(f"voice: {len(records)} chunks, Kokoro {name} (local, free)")
    return records


def assemble(beats: list[Beat], records: list[dict], work: Path, rate_out: int = 48000) -> tuple[np.ndarray, list[dict]]:
    """Join chunks with their pauses, beats with a breath, chapters with a longer one. Returns voice @48k and chunk placements."""
    from tubeforge.media import mastering
    parts, pos, placed = [np.zeros(int(LEAD * rate_out), np.float32)], LEAD, []
    last_chapter = beats[0].chapter if beats else ""
    by_beat: dict[int, list[dict]] = {}
    for r in records:
        by_beat.setdefault(r["beat"], []).append(r)
    for beat in beats:
        if beat.chapter != last_chapter:
            gap = CHAPTER_GAP - BEAT_GAP
            parts.append(np.zeros(int(gap * rate_out), np.float32))
            pos += gap
            last_chapter = beat.chapter
        for r in by_beat[beat.index]:
            x, rate = read_wav(work / "voice" / r["wav"])
            x = trim(x, rate)
            if rate != rate_out:
                x = mastering.resample_soxr(x, rate, rate_out)
            placed.append({**r, "start": pos, "end": pos + len(x) / rate_out})
            parts.append(x.astype(np.float32))
            pos += len(x) / rate_out
            silence = r["pause"] if r is not by_beat[beat.index][-1] else max(r["pause"], BEAT_GAP)
            parts.append(np.zeros(int(silence * rate_out), np.float32))
            pos += silence
    parts.append(np.zeros(int(TAIL * rate_out), np.float32))
    return np.concatenate(parts), placed


# ───────────────────────────── words ─────────────────────────────

def align_words(voice48: np.ndarray, placed: list[dict], *, log=print) -> tuple[list[dict], dict]:
    """Whisper forced alignment per chunk (English). A chunk that cannot be aligned falls back to a character estimate, recorded."""
    from tubeforge.media import mastering
    from tubeforge.media.word_timing import WhisperLineAligner, estimate_words
    audio16 = mastering.resample_soxr(voice48, 48000, 16000)
    try:
        aligner = WhisperLineAligner(language="en", threads=2)
    except Exception as error:  # noqa: BLE001
        aligner, reason = None, f"aligner unavailable: {error}"
        log(reason)
    words, fallback = [], 0
    for c in placed:
        tokens = c["text"].split()
        measured = None
        if aligner is not None:
            lo = max(0.0, c["start"] - 0.05)
            clip = audio16[int(lo * 16000): int((c["end"] + 0.05) * 16000)]
            try:
                got = aligner.align(clip, c["text"])
                if len(got) == len(tokens):
                    measured = [(t, lo + s, lo + e) for t, (_, s, e) in zip(tokens, got)]
            except Exception:  # noqa: BLE001
                measured = None
        if measured is None:
            fallback += 1
            measured = [(w.word, w.start, w.end) for w in estimate_words(c["text"], c["start"], c["end"])]
        words += [{"w": t, "s": round(s, 3), "e": round(e, 3), "b": c["beat"]} for t, s, e in measured]
    return words, {"chunks": len(placed), "estimated": fallback, "method": "faster-whisper small forced alignment, estimate fallback"}


def _norm(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower())


def find_cue(words: list[dict], cue: str, after: int) -> int | None:
    """Index of the first spoken word (at or after ``after``) matching the first token of ``cue`` by prefix."""
    target = _norm(cue.split()[0]) if cue.strip() else ""
    if not target:
        return None
    for i in range(after, len(words)):
        w = _norm(words[i]["w"])
        if w and (w.startswith(target) or target.startswith(w) and len(w) >= 4):
            return i
    return None


def resolve_cues(beats: list[Beat], words: list[dict], windows: list[tuple[float, float]]) -> tuple[list[dict], list[dict]]:
    """Turn every ``"at": "word"`` into seconds from the beat start (``"_t"``; lists -> ``"_ts"``) and every sfx word into an absolute time."""
    scenes, sfx = [], []
    for beat, (a, b) in zip(beats, windows):
        bw = [w for w in words if w["b"] == beat.index]
        cursor = 0

        def when(cue):
            nonlocal cursor
            i = find_cue(bw, cue, cursor)
            if i is None:
                i = find_cue(bw, cue, 0)
            if i is None:
                return None
            cursor = i + 1
            return round(bw[i]["s"] - a, 3)

        def walk(node):
            if isinstance(node, dict):
                out = {}
                for k, v in node.items():
                    if k == "sfx":
                        continue
                    if k == "at" and isinstance(v, str):
                        out["_t"] = when(v)
                    elif k == "at" and isinstance(v, list) and all(isinstance(x, str) for x in v):
                        out["_ts"] = [when(x) for x in v]
                    else:
                        out[k] = walk(v)
                return out
            if isinstance(node, list):
                return [walk(x) for x in node]
            return node

        raw_params = beat.params
        if beat.kind == "chat" and raw_params.get("stamp") and "at" in raw_params:
            # Match message cues first so a repeated stamp word can match its later occurrence.
            raw_params = {k: v for k, v in raw_params.items() if k != "at"}
            raw_params["at"] = beat.params["at"]
        params = walk(raw_params)
        if beat.kind == "sketch" and params.get("keep") and scenes and scenes[-1]["kind"] == "sketch" and scenes[-1]["ch"] == beat.chapter:
            # Snapshot the prior canvas, rather than relying on browser playback order.
            from copy import deepcopy
            inherited = deepcopy(scenes[-1]["p"].get("elements", []))
            for element in inherited:
                element["_held"] = True
            params["elements"] = inherited + params.get("elements", [])
        for word, cue in (beat.params.get("sfx") or {}).items():
            if cue == "none":
                continue
            if word == "^":
                t = a + 0.25
            else:
                i = find_cue(bw, word, 0)
                t = bw[i]["s"] if i is not None else None
            if t is not None:
                sfx.append({"t": round(t, 3), "cue": cue, "beat": beat.index})
        scenes.append({"i": beat.index, "kind": beat.kind, "ch": beat.chapter, "chTitle": beat.chapter_title, "a": a, "b": b,
                       "p": params, "vs": bw[0]["s"] if bw else a, "ve": bw[-1]["e"] if bw else b})
    return scenes, sfx


def envelope(voice48: np.ndarray, total: float, fps: int = FPS) -> list[float]:
    """Voice loudness per frame (0..1, smoothed) for the audio-reactive layer."""
    hop = 48000 // fps
    n = int(total * fps)
    x = np.pad(voice48, (0, max(0, n * hop - len(voice48))))[: n * hop].reshape(n, hop)
    rms = np.sqrt((x ** 2).mean(1))
    ref = np.percentile(rms[rms > 1e-4], 95) if (rms > 1e-4).any() else 1.0
    env = np.clip(rms / ref, 0, 1)
    out, s = [], 0.0
    for v in env:
        s = v if v > s else s * 0.82 + v * 0.18
        out.append(round(float(s), 3))
    return out


END_SCREEN_RANGE = (5.0, 20.0)  # seconds YouTube allows for end-screen elements
DEFAULT_END_SCREEN_SECONDS = 5.0
# YouTube Studio's end-screen editor on a 1920x1080 video (docs/images/youtube-studio-end-screen-editor.jpg). The kit's K.endscreen draws to
# these numbers and rendering/tech/frames.audit_scenes() checks them.
YT_SAFE_ZONE = {"left": 44, "top": 141, "right": 1876, "bottom": 916}
YT_VIDEO_SLOT = (620, 349)  # default video / playlist card
YT_SUBSCRIBE_SLOT = (300, 300)  # channel circle, cannot be resized
YT_SLOT_GAP = 24


def end_screen_seconds(spec: dict) -> float:
    """Length of the silent-narration end card (spec ``end_screen``: seconds, 0/absent = none), kept inside YouTube's 5-20 s window."""
    raw = spec.get("end_screen")
    value = DEFAULT_END_SCREEN_SECONDS if raw is True else float(raw or 0)
    return 0.0 if value <= 0 else min(max(value, END_SCREEN_RANGE[0]), END_SCREEN_RANGE[1])


def build_timeline(beats: list[Beat], voice48: np.ndarray, placed: list[dict], words: list[dict], spec: dict) -> dict:
    """``voice48`` already includes the end-screen tail (zeros) when the spec asks for one."""
    tail = end_screen_seconds(spec)
    total = len(voice48) / 48000 - tail
    starts = []
    for beat in beats:
        first = next(c for c in placed if c["beat"] == beat.index)
        starts.append(max(0.0, first["start"] - 0.3))
    starts[0] = 0.0
    windows = [(starts[i], starts[i + 1] if i + 1 < len(starts) else total) for i in range(len(starts))]
    scenes, sfx = resolve_cues(beats, words, windows)
    chapters, seen = [], set()
    for s in scenes:
        if s["ch"] not in seen:
            seen.add(s["ch"])
            chapters.append({"id": s["ch"], "title": s["chTitle"], "t": s["a"]})
    if spec.get("hud") is True:
        # Snapshot state at each beat: frame rendering may seek or run in chunks.
        from copy import deepcopy

        state = {"rail": None, "dock": []}
        chapter = None
        for scene in scenes:
            if scene["ch"] != chapter:
                chapter = scene["ch"]
                state.update(deepcopy(spec.get("hud_chapters", {}).get(chapter, {})))
            state.update(deepcopy(scene["p"].get("hud", {})))
            scene["hud"] = deepcopy(state)
    if tail:
        scenes.append({"i": len(scenes), "a": round(total, 3), "b": round(total + tail, 3), "kind": "endscreen",
                       "p": {"h": spec.get("end_screen_headline", "Thanks for watching"), "sub": spec.get("end_screen_sub", f"Subscribe for more {spec.get('topic', 'tech')}")},
                       "ch": scenes[-1]["ch"], "chTitle": ""})
        total += tail
    return {"fps": FPS, "total": round(total, 3), "end_screen": tail, "scenes": scenes, "words": words, "sfx": sfx, "chapters": chapters,
            "env": envelope(voice48, total), "brand": spec.get("brand", "ProtoTech"), "topic": spec.get("topic", "Tech"),
            "theme": spec.get("theme", "black"), "story": spec.get("story"), **({"hud": True} if spec.get("hud") is True else {})}


# ───────────────────────────── art ─────────────────────────────

# Shared picture rules a spec picks with "art_style"; a spec's own "board_style" wins. Each art entry then says only what the scene shows.
ART_STYLES = {
    "white-editor": (
        "Create a cinematic, clean 16:9 visual for a software engineering video. White theme: pure white (#ffffff) page, white and very "
        "light grey interface panels with thin near-black outlines and soft shadows, accents burnt orange #b83f08, cobalt #174fc0, "
        "green #13733b and red #b4232d. No dark, black or charcoal backgrounds or screens. Realistic developer-tool look, mature, crisp "
        "and uncluttered, thin precise connecting lines. No cartoon characters, mascots, robots, toy-like objects, racing or gaming "
        "imagery, podiums, trophies or logos. No words, letters or digits anywhere: draw labels and code as plain grey or coloured bars. "
        "Do not invent metrics, names or stages, and do not show an outcome the scene does not state. Leave clear space for labels added later."),
}


def art_style(spec: dict) -> str:
    style = spec.get("board_style") or ART_STYLES.get(spec.get("art_style", ""))
    if not style:
        raise LongformError(f'spec needs "board_style" or "art_style" (one of {sorted(ART_STYLES)}) to draw pictures')
    return style


def draw_art(spec: dict, folder: Path, names: list[str] | None = None, *, max_images: int = 40, log=print) -> dict:
    """Codex single-image calls (sharp, not sheet panels), catalogued so the same prompt is never drawn twice."""
    from tubeforge.assets.image_catalog import ImageCatalog
    from tubeforge.docu.images import CatalogedProvider, CodexImageProvider
    from tubeforge.docu.storyboard import ImageRequest
    folder.mkdir(parents=True, exist_ok=True)
    provider = CatalogedProvider(CodexImageProvider(max_images=max_images), ImageCatalog(), topic="longform-tech", used_by=spec["slug"])
    state = {}
    for name, scene in spec["art"].items():
        if names and name not in names:
            continue
        if (folder / f"{name}.png").is_file():
            state[name] = "exists"
            continue
        prompt = f"{art_style(spec)} Scene: {scene}"
        request = ImageRequest(name, "scene", prompt, hashlib.sha256(prompt.encode()).hexdigest(), f"{name}.png")
        try:
            path = provider.get(request, folder)
        except Exception as error:  # noqa: BLE001 - one failed picture must not stop the others
            detail = " ".join(str(getattr(error, "stderr", "") or getattr(error, "output", "") or error).split())
            state[name] = f"failed: {type(error).__name__}: {detail[-300:]}"  # the tail holds the reason (quota, auth, timeout)
            log(f"art {name}: {state[name]}")
            continue
        if path.suffix.lower() != ".png":
            from PIL import Image
            with Image.open(path) as image:
                image.save(folder / f"{name}.png")
        state[name] = "reused" if getattr(provider, "last_reused", False) else "drawn"
        log(f"art {name}: {state[name]}")
    return state


# ───────────────────────────── audio ─────────────────────────────

def load_sfx(path: Path, cue: str) -> np.ndarray:
    import soundfile as sf
    from tubeforge.media import mastering
    x, rate = sf.read(str(path), dtype="float32", always_2d=True)
    x = x.mean(1)
    if rate != 48000:
        x = mastering.resample_soxr(x, rate, 48000)
    limit = int(SFX_MAX_SECONDS.get(cue, 1.8) * 48000)
    if len(x) > limit:
        x = x[:limit]
        fade = min(len(x), int(0.25 * 48000))
        x[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)
    peak = float(np.abs(x).max() or 1.0)
    return x / peak * SFX_PEAK.get(cue, SFX_PEAK["default"])


def curated_takes(spec: dict, root: Path, cues: list[str]) -> dict[str, Path]:
    """Spec ``"sfx_library": "curated"``: one take per cue family from data/assets-library/curated-sfx.json, picked with a seed made from the
    spec slug (or ``sfx_seed``), so two videos never share the same click. Every take goes through the rights gate. Families the catalogue lacks
    (or whose file is missing) are simply absent, and the mixer falls back to the synthetic sound for them."""
    import random

    from tubeforge.assets import rights
    catalogue_path = root / "data/assets-library/curated-sfx.json"
    if not catalogue_path.is_file():
        return {}
    data = json.loads(catalogue_path.read_text(encoding="utf-8"))
    library = root / data.get("library", "data/assets-library/library")
    rng = random.Random(str(spec.get("sfx_seed", spec.get("slug", "video"))))
    picked: dict[str, Path] = {}
    for cue in sorted(set(cues)):
        takes = [t for t in data.get("families", {}).get(cue, []) if rights.verdict(t["path"]) == "ok" and (library / t["path"]).is_file()]
        if takes:
            rights.assert_usable(takes[0]["path"])
            picked[cue] = library / rng.choice(takes)["path"]
    return picked


def looped_track(path: Path, count: int, *, ffmpeg: str = "ffmpeg", crossfade: float = 4.0) -> np.ndarray:
    """Mono 48 kHz bed of ``count`` samples; a track shorter than that repeats with an equal-power crossfade
    at every seam (a short song tiled end-to-start clicks and restarts audibly every loop in a 30-minute film)."""
    raw = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "f32le", "-"],
                         capture_output=True, check=True, timeout=300).stdout
    x = np.frombuffer(raw, np.float32).copy()
    loud = np.flatnonzero(np.abs(x) > 0.003)
    if loud.size:
        x = x[loud[0]: loud[-1] + 1]  # drop edge silence so the loop does not breathe
    if len(x) < count:
        # a song that fades out would dip at every seam: cut at the last half-second still near its normal level
        w = 24000
        level = 20 * np.log10(np.sqrt(np.mean(x[: len(x) // w * w].reshape(-1, w) ** 2, axis=1)) + 1e-9)
        keep = np.flatnonzero(level >= np.median(level) - 4)
        if keep.size:
            x = x[: (keep[-1] + 1) * w]
    xf = min(int(crossfade * 48000), len(x) // 4)
    if len(x) >= count or xf <= 0:
        out = np.resize(x, count)
    else:
        ramp = np.linspace(0, np.pi / 2, xf, dtype=np.float32)
        fade_in, fade_out = np.sin(ramp), np.cos(ramp)
        out = x.copy()
        while len(out) < count:
            tail = out[-xf:] * fade_out + x[:xf] * fade_in
            out = np.concatenate([out[:-xf], tail, x[xf:]])
        out = out[:count]
    f = min(len(out), int(0.4 * 48000))
    out[:f] *= np.linspace(0, 1, f, dtype=np.float32)
    f = min(len(out), int(1.5 * 48000))
    out[-f:] *= np.linspace(1, 0, f, dtype=np.float32)
    return out.astype(np.float32)


def build_bed(spec: dict, roots: list[Path], seconds: float, chapters: list[dict], *, ffmpeg: str = "ffmpeg") -> tuple[np.ndarray, list[dict]]:
    """Rotate the licensed tracks every few chapters (crossfaded) so a long film never sits on one loop."""
    import time

    from tubeforge.rendering.shorts.audio import load_track_bed
    from tubeforge.pipeline.tech_short import find_music
    n = int(seconds * 48000)
    music = spec["music"]
    if any(t.get("chapters") for t in music):
        # explicit plan: a track listing "chapters" plays there; the first track without a list plays everywhere else
        default = next(t for t in music if not t.get("chapters"))
        pick = [next((t for t in music if c["id"] in t.get("chapters", [])), default) for c in chapters]
        cuts, plan = [], []
        for i, c in enumerate(chapters):
            if i and pick[i] is not pick[i - 1]:
                cuts.append(c["t"]); plan.append(pick[i - 1])
        cuts.append(seconds); plan.append(pick[-1])
    else:
        cuts = [c["t"] for i, c in enumerate(chapters) if i and i % 4 == 0] + [seconds]
        plan = [music[k % len(music)] for k in range(len(cuts))]
    bed, used, start, fade = np.zeros(n, np.float32), [], 0.0, int(3.0 * 48000)
    for k, end in enumerate(cuts):
        track = plan[k]
        a, b = int(start * 48000), min(n, int(end * 48000) + fade)
        path = find_music(track["file"], roots)
        seg = looped_track(path, b - a, ffmpeg=ffmpeg) if isinstance(path, Path) else \
            load_track_bed(path, b - a, ffmpeg=ffmpeg, deadline=time.monotonic() + 300, cancelled=lambda: False)
        if a:
            f = min(fade, b - a)
            seg[:f] *= np.linspace(0, 1, f, dtype=np.float32)
        bed[a:b] += seg[: b - a]
        used.append({"from": round(start, 1), "to": round(end, 1), **track})
        start = end
    return bed, used


DEFAULT_BED_BELOW_VOICE_DB = 28.0  # -28 dB below voice so BGM stays subtle across 30-60 min courses


def mix_audio(voice48: np.ndarray, timeline: dict, spec: dict, root: Path, music_roots: list[Path], work: Path, *, ffmpeg: str = "ffmpeg") -> dict:
    import math
    import soundfile as sf

    from tubeforge.media import mix
    bed, used = build_bed(spec, music_roots, len(voice48) / 48000, timeline["chapters"], ffmpeg=ffmpeg)
    bed_db = float(spec.get("bed_below_voice_db", DEFAULT_BED_BELOW_VOICE_DB))
    if not math.isfinite(bed_db) or bed_db < 0:
        raise ValueError(f"bed_below_voice_db must be finite and >= 0 (got {bed_db!r})")
    mixed = mix.narration_mix(voice48, 48000, bed, ffmpeg=ffmpeg, bed_below_voice_db=bed_db)
    out = mixed.mix.copy()
    stereo = out.ndim == 2
    sfx_dir = root / spec["sfx_dir"]
    curated = curated_takes(spec, root, [c["cue"] for c in timeline["sfx"]]) if spec.get("sfx_library") == "curated" else {}
    placed = []
    for cue in timeline["sfx"]:
        path = curated.get(cue["cue"]) or sfx_dir / f"{cue['cue']}.wav"
        if not path.is_file():
            continue
        x = load_sfx(path, cue["cue"])
        a = int(cue["t"] * 48000)
        b = min(a + len(x), out.shape[-1])
        if stereo:
            out[:, a:b] += x[: b - a]
        else:
            out[a:b] += x[: b - a]
        placed.append(cue)
    raw = work / "mix-raw.wav"
    sf.write(str(raw), out.T if stereo else out, 48000, subtype="FLOAT")
    report = mix.master_or_glue(raw, work / "master.wav", ffmpeg=ffmpeg, rate=48000)
    raw.unlink(missing_ok=True)
    return {"bed": mixed.info, "music": used, "sfx_placed": len(placed), "master": report,
            "sfx_library": {k: str(v.relative_to(root)) if v.is_relative_to(root) else str(v) for k, v in curated.items()}}


# ───────────────────────────── checks ─────────────────────────────

def encoded_crf(path: Path) -> float | None:
    """The CRF x264 wrote into its settings SEI near the start of the stream (None if not found)."""
    with open(path, "rb") as handle:
        head = handle.read(8_000_000)
    match = re.search(rb"crf=([0-9.]+)", head)
    return float(match.group(1)) if match else None


def check_final(final: Path, *, expected_seconds: float | None = None, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> dict:
    from tubeforge.media import finish
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_type,width,height,bit_rate", "-show_entries",
                          "format=duration,bit_rate", "-of", "json", str(final)], capture_output=True, text=True, check=True).stdout
    info = json.loads(out)
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    loud = finish.encoded_loudness(final, ffmpeg=ffmpeg)
    decode = subprocess.run([ffmpeg, "-v", "error", "-i", str(final), "-f", "null", "-"], capture_output=True, text=True)
    mbps = int(info["format"].get("bit_rate", 0)) / 1e6
    crf = encoded_crf(final)  # mostly-black explainer frames need few bits: judge a CRF encode by its CRF, not a bitrate floor
    checks = [
        ("size", (video["width"], video["height"]) == (1920, 1080), f"{video['width']}x{video['height']}"),
        ("audio", any(s["codec_type"] == "audio" for s in info["streams"]), "audio stream"),
        ("loudness", -15.0 <= float(loud["input_i"]) <= -13.0 and float(loud["input_tp"]) <= -1.0, f"{loud['input_i']} LUFS, TP {loud['input_tp']}"),
        ("quality", mbps >= 3.0 or (crf is not None and crf <= 18), f"{mbps:.1f} Mbps overall, x264 crf {crf}"),
        ("decode", decode.returncode == 0 and not decode.stderr.strip(), decode.stderr.strip()[:120] or "clean"),
    ]
    if expected_seconds is not None:
        got = float(info["format"]["duration"])
        checks.append(("duration", abs(got - expected_seconds) <= 1.0, f"{got:.1f}s vs timeline {expected_seconds:.1f}s"))
    return {"status": "PASS" if all(ok for _, ok, _ in checks) else "FAIL", "duration": float(info["format"]["duration"]),
            "checks": [{"check": n, "status": "PASS" if ok else "FAIL", "detail": d} for n, ok, d in checks]}


def youtube_chapters(timeline: dict) -> str:
    lines = []
    for c in timeline["chapters"]:
        s = int(c["t"]) if lines else 0
        lines.append(f"{s // 3600:d}:{s // 60 % 60:02d}:{s % 60:02d} {c['title']}" if timeline["total"] >= 3600 else f"{s // 60:d}:{s % 60:02d} {c['title']}")
    return "\n".join(lines)


def description(spec: dict, timeline: dict) -> str:
    """Ready-to-paste YouTube description: summary, what you'll learn, companion links, chapters from measured times, notes, credits, hashtags."""
    yt = spec.get("youtube", {})
    parts = [yt.get("summary", "").strip()]
    if yt.get("learn"):
        parts.append("In this video:\n" + "\n".join(f"• {x}" for x in yt["learn"]))
    website_cfg = spec.get("website") if isinstance(spec.get("website"), dict) else None
    if website_cfg:
        link_lines: list[str] = []
        if website_cfg.get("article_url"):
            label = str(website_cfg.get("article_label") or "Companion article").strip()
            link_lines.append(f"{label}: {website_cfg['article_url']}")
        if website_cfg.get("github_url"):
            gh_label = str(website_cfg.get("github_label") or "Companion GitHub folder").strip()
            link_lines.append(f"{gh_label}: {website_cfg['github_url']}")
        for item in website_cfg.get("github_links") or []:
            if isinstance(item, dict) and item.get("url"):
                url = str(item["url"]).strip()
                label = str(item.get("label") or "Companion GitHub resource").strip()
                if url and url not in "\n".join(link_lines):
                    link_lines.append(f"{label}: {url}")
        if link_lines:
            parts.append("Resources\n" + "\n".join(link_lines))
    parts.append("Chapters\n" + youtube_chapters(timeline))
    if yt.get("notes"):
        parts.append(yt["notes"])
    credits = [t["credit"] for t in spec.get("music", []) if t.get("credit")]
    if spec.get("description_extra"):
        credits.append(spec["description_extra"])
    if credits:
        parts.append("Credits\n" + "\n\n".join(credits))
    if yt.get("hashtags"):
        parts.append(" ".join(yt["hashtags"]))
    text = "\n\n".join(p for p in parts if p)
    if len(text) > 5000:
        raise LongformError(f"description is {len(text)} characters; YouTube allows 5000")
    return text + "\n"


def srt(words: list[dict], path: Path, max_words: int = 9) -> Path:
    def stamp(t):
        ms = int(round(t * 1000))
        return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
    out, group = [], []
    for w in words + [None]:
        if w is not None and group and (len(group) >= max_words or w["s"] - group[-1]["e"] > 0.5 or w["b"] != group[-1]["b"]):
            out.append(group)
            group = []
        if w is not None:
            group.append(w)
    path.write_text("".join(f"{i}\n{stamp(g[0]['s'])} --> {stamp(g[-1]['e'])}\n{' '.join(x['w'] for x in g)}\n\n" for i, g in enumerate(out, 1)),
                    encoding="utf-8")
    return path


def copy_assets(root: Path, spec_dir: Path, work: Path) -> None:
    """Fonts, logos and screenshots next to the staged page so relative URLs resolve."""
    from tubeforge.rendering.tech import frames
    shutil.copy(frames.FONT, work / "Inter-Variable.ttf")
    for name in ("story_map.js", "chalk_icons.js", "agent_scenes_codex.js", "agent_scenes_agy.js"):
        shutil.copy(frames.FONT.parents[2] / "tech" / name, work / name)
    for sub in ("logos", "shots", "fonts"):
        src = root / "assets" / "longform-tech" / sub
        if src.is_dir():
            shutil.copytree(src, work / sub, dirs_exist_ok=True)
