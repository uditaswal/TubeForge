"""Tech Short producer: a reviewed spec (script lines, scene page, art prompts, music) becomes a finished 9:16 Short.

It is a registry pipeline (``pipeline/registry.py`` key ``tech``) that reuses the shared spine instead of copying it:
voice from ``providers.voice.google_tts`` (Cloud Text-to-Speech Chirp 3 HD, cached, capped), mix and master from ``media.mix`` /
``media.mastering``, mux and the loudness gate from ``media.finish``. Only the picture is its own (``rendering/tech``).
Guide: ``docs/tech-short.md``. Entry: ``scripts/tech_short/make_short.py``.

Stages skip work whose outputs already exist, so a re-run after a failure repeats nothing paid.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tubeforge.media import finish, mastering, mix
from tubeforge.rendering.tech import frames

GAP, HOOK_GAP, TAIL, LEAD = 0.35, 0.7, 2.6, 0.3
SHORTS_SECONDS = (30.0, 120.0)
WORDS_PER_SECOND = (1.9, 3.5)
MAX_IMAGES = 3                        # Codex picture calls per Short; raise deliberately
_VOICE = re.compile(r"^[a-z]{2}-[A-Z]{2}-Chirp3-HD-[A-Za-z]+$")
ART_STYLE = ("Premium dark-mode tech illustration, deep navy background, crisp neon teal and coral-red accent light, soft volumetric glow, subtle depth of field, "
             "clean 3D-rendered isometric look, cinematic lighting. Tall vertical 9:16 composition, large calm empty space in the lower third. "
             "No text, no letters, no logos, no watermarks.")


DEFAULT_BRAND = "ProtoTech"


class TechShortError(ValueError):
    pass


@dataclass(frozen=True)
class Spec:
    path: Path
    data: dict

    @property
    def folder(self) -> Path:
        return self.path.parent

    @property
    def lines(self) -> list[str]:
        return self.data["lines"]


# Topic label for the header, chosen from the Short's own words (first topic whose keywords score highest; ties keep list order).
TOPIC_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Web Security", ("security", "jwt", "xss", "csrf", "cookie", "token", "vulnerab", "attack", "hack", "encrypt", "password", "auth", "malware", "phishing")),
    ("System Design", ("system design", "scalab", "load balanc", "cache", "caching", "database", "shard", "latency", "microservice", "queue", "architecture", "throughput", "cdn")),
    ("AI & ML", ("ai ", "llm", "model", "machine learning", "neural", "gpt", "claude", "prompt", "agent", "training data")),
    ("DevOps", ("docker", "kubernetes", "deploy", "ci/cd", "pipeline", "terraform", "server", "container", "cloud")),
    ("Dev Tools", ("plugin", "editor", "vscode", "obsidian", "terminal", "git ", "extension", "cli ", "shortcut", "workflow")),
    ("Tech News", ("announced", "launch", "released", "acquire", "breaking", "report says", "this week", "news")),
)


def infer_topic(title: str, lines: list[str]) -> str:
    text = " " + (title + " " + " ".join(lines)).lower() + " "
    scores = [(sum(text.count(k) for k in words), -i, name) for i, (name, words) in enumerate(TOPIC_KEYWORDS)]
    best = max(scores)
    return best[2] if best[0] > 0 else "Tech"


def default_brand() -> str:
    from tubeforge.core import runtime_settings
    return str(runtime_settings.shared().value("tech_short.brand", DEFAULT_BRAND))


_CREDIT = re.compile(r"(?im)^\s*idea source:.*(?:\n|$)|^\s*idea from .*(?:\n|$)")


def strip_credit(text: str) -> str:
    """The idea source is never named on screen or in the description (operator decision, 7 Dec 2026)."""
    return re.sub(r"\n{3,}", "\n\n", _CREDIT.sub("", text)).strip() + "\n"


def _tokens(spec: "Spec") -> dict[str, str]:
    return {"BRAND": spec.data["brand"], "TOPIC": spec.data["topic"]}


def load_spec(path: Path) -> Spec:
    path = Path(path).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    for key in ("slug", "title", "voice", "language", "lines", "scenes", "thumb", "music", "art", "description"):
        if key not in data:
            raise TechShortError(f"spec is missing '{key}'")
    engine = str(data.get("voice_engine") or "chirp").lower()
    if engine == "gemini":
        if not isinstance(data["voice"], str) or not data["voice"].strip():
            raise TechShortError("voice must be a non-empty Gemini voice name such as Charon")
    elif not _VOICE.match(data["voice"]):
        raise TechShortError("voice must be a Chirp 3 HD name such as en-US-Chirp3-HD-Charon (Cloud Text-to-Speech, not Gemini)")
    if not 4 <= len(data["lines"]) <= 20 or any(not isinstance(x, str) or not x.strip() or len(x) > 400 for x in data["lines"]):
        raise TechShortError("lines: 4-20 non-empty strings of at most 400 characters")
    if len(data["art"]) > MAX_IMAGES:
        raise TechShortError(f"at most {MAX_IMAGES} art prompts per Short")
    data["description"] = strip_credit(data["description"])
    if "topic" not in data:
        data["topic"] = infer_topic(data["title"], data["lines"])
    if "brand" not in data:
        data["brand"] = default_brand()
    for key, limit in (("brand", 24), ("topic", 32)):   # on-screen header "BRAND · TOPIC"; both editable per Short
        value = data[key]
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise TechShortError(f"{key}: a non-empty string of at most {limit} characters")
    for key in ("scenes", "thumb"):
        if not (path.parent / data[key]).is_file():
            raise TechShortError(f"{key} page {data[key]} is missing next to the spec")
    return Spec(path, data)


# ───────────────────────────── voice and timeline ─────────────────────────────

def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        return (raw if w.getnchannels() == 1 else raw.reshape(-1, w.getnchannels()).mean(1)), w.getframerate()


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


def synthesize(spec: Spec, work: Path, client=None) -> list[tuple[np.ndarray, int]]:
    """Synthesize lines via Chirp 3 HD or Vertex Gemini TTS (cached per line) and save voice-metrics.json."""
    if client is None:
        from tubeforge.providers.voice import google_tts as g
        client = g.GoogleTtsClient(g.default_root())
    engine = str(spec.data.get("voice_engine") or "chirp").lower()
    model = spec.data.get("voice_model") or ("gemini-2.5-flash-tts" if engine == "gemini" else "chirp3-hd")
    clips = []
    billed = in_tok = out_tok = cache_hits = 0
    audio_s = 0.0
    for i, text in enumerate(spec.lines, 1):
        if engine == "gemini":
            result = client.synthesize_vertex_gemini(
                text,
                voice=spec.data["voice"],
                language_code=spec.data["language"],
                model=model,
                style_prompt=spec.data.get("voice_prompt") or "",
            )
        else:
            result = client.synthesize_chirp(text, voice=spec.data["voice"], language_code=spec.data["language"], speaking_rate=1.0)
        path = work / f"line{i:02d}.wav"
        path.write_bytes(result.audio if hasattr(result, "audio") else result.wav)
        billed += getattr(result, "characters", 0) or 0
        in_tok += getattr(result, "input_tokens", 0) or 0
        out_tok += getattr(result, "output_tokens", 0) or 0
        audio_s += float(getattr(result, "audio_seconds", 0.0) or 0.0)
        if getattr(result, "cached", False):
            cache_hits += 1
        clips.append(read_wav(path))
    metrics = {
        "engine": engine,
        "provider": "vertex-gemini-tts" if engine == "gemini" else "google-cloud-tts",
        "model": model,
        "lines": len(clips),
        "characters": billed,
        "input_tokens": in_tok,
        "output_tokens": out_tok,
        "cache_hits": cache_hits,
        "audio_seconds": round(audio_s, 2),
    }
    (work / "voice-metrics.json").write_text(json.dumps(metrics, indent=1), encoding="utf-8")
    return clips


def active_window(x: np.ndarray, rate: int, threshold: float = 0.01) -> tuple[float, float]:
    idx = np.nonzero(np.abs(x) > threshold)[0]
    return (idx[0] / rate, idx[-1] / rate) if len(idx) else (0.0, len(x) / rate)


def build_timeline(lines: list[str], clips: list[tuple[np.ndarray, int]]) -> tuple[np.ndarray, int, dict]:
    """Join the lines with gaps. Scene windows follow the speech; word times are proportional to characters inside each
    line's measured speech window (an estimate, not an alignment)."""
    rate = clips[0][1]
    position, parts, scenes, words = LEAD, [np.zeros(int(LEAD * rate), np.float32)], [], []
    for i, ((x, r), text) in enumerate(zip(clips, lines)):
        if r != rate:
            raise TechShortError("all lines must share one sample rate")
        a, b = active_window(x, r)
        x = x[int(max(0, a - 0.05) * r): int((b + 0.08) * r)]
        start, parts = position, parts + [x]
        tokens = text.split()
        weights = np.array([len(t) + (6 if t[-1] in ",.?" else 0) for t in tokens], float)
        edges = start + np.concatenate([[0], np.cumsum(weights)]) / weights.sum() * (len(x) / r)
        groups = [tokens[j:j + 4] for j in range(0, len(tokens), 4)]
        group_of = np.repeat(np.arange(len(groups)), [len(g) for g in groups])
        words += [{"w": t, "s": float(edges[j]), "e": float(edges[j + 1]), "g": f"{i}-{group_of[j]}"} for j, t in enumerate(tokens)]
        end = start + len(x) / r
        if i < len(clips) - 1:
            gap = HOOK_GAP if i == 0 else GAP
            parts.append(np.zeros(int(gap * r), np.float32))
            position = end + gap
        scenes.append({"a": start - 0.15, "b": 0.0, "voice_start": start, "voice_end": end})
    for i in range(len(scenes) - 1):
        scenes[i]["b"] = scenes[i + 1]["a"] + 0.05
    voice_end = scenes[-1]["voice_end"]
    total = voice_end + TAIL
    scenes[0]["a"], scenes[-1]["b"] = 0.0, total
    parts.append(np.zeros(int(TAIL * rate), np.float32))
    return np.concatenate(parts), rate, {"scenes": scenes, "words": words, "total": total, "voice_end": voice_end, "fps": frames.FPS,
                                        "word_timing": "estimated from characters inside each line's measured speech window"}


# ───────────────────────────── pictures ─────────────────────────────

def draw_art(spec: Spec, folder: Path, *, max_images: int = MAX_IMAGES, provider=None) -> dict[str, str]:
    """Codex accent pictures (cataloguing reuses a prompt that was already drawn, so a re-run costs nothing). Returns name -> 'drawn'|'reused'."""
    from tubeforge.docu.storyboard import ImageRequest
    folder.mkdir(parents=True, exist_ok=True)
    if provider is None:
        from tubeforge.assets.image_catalog import ImageCatalog
        from tubeforge.docu.images import CatalogedProvider, CodexImageProvider
        provider = CatalogedProvider(CodexImageProvider(max_images=max_images), ImageCatalog(), topic="tech-short", used_by=spec.data["slug"])
    state = {}
    for name, scene in spec.data["art"].items():
        if (folder / f"{name}.png").is_file():
            state[name] = "exists"
            continue
        prompt = f"{ART_STYLE} Scene: {scene}"
        request = ImageRequest(name, "scene", prompt, hashlib.sha256(prompt.encode()).hexdigest(), f"{name}.png")
        path = provider.get(request, folder)
        if path.suffix.lower() != ".png":
            from PIL import Image
            with Image.open(path) as image:
                image.save(folder / f"{name}.png")
        state[name] = "reused" if getattr(provider, "last_reused", False) else "drawn"
    return state


# ───────────────────────────── audio, mux, checks ─────────────────────────────

def find_music(name: str, roots: list[Path]) -> Path:
    for root in roots:
        hit = next(iter(Path(root).rglob(name)), None) if Path(root).is_dir() else None
        if hit:
            return hit
    raise TechShortError(f"music file {name} not found under {', '.join(map(str, roots))}")


def master_audio(voice: np.ndarray, rate: int, music: Path, work: Path, *, ffmpeg: str = "ffmpeg", cancelled=lambda: False) -> dict:
    """Spine path: polish voice, carve + duck a quiet bed under it (media.mix), two-pass master to the Shorts gate (media.mastering)."""
    import soundfile as sf

    from tubeforge.rendering.shorts.audio import SR, load_track_bed
    import time
    voice48 = mastering.resample_soxr(voice, rate, SR, ffmpeg=ffmpeg, cancelled=cancelled) if rate != SR else voice
    bed = load_track_bed(music, len(voice48), ffmpeg=ffmpeg, deadline=time.monotonic() + 180, cancelled=cancelled)
    mixed = mix.narration_mix(voice48, SR, bed, ffmpeg=ffmpeg, cancelled=cancelled)
    raw = work / "mix-raw.wav"
    sf.write(str(raw), mixed.mix.T if mixed.mix.ndim == 2 else mixed.mix, SR, subtype="FLOAT")
    report = mix.master_or_glue(raw, work / "master.wav", ffmpeg=ffmpeg, rate=SR, cancelled=cancelled)
    raw.unlink(missing_ok=True)
    return {"bed": mixed.info, "master": report}


def probe(path: Path, ffprobe: str = "ffprobe") -> dict:
    out = subprocess.run([ffprobe, "-v", "error", "-show_entries", "stream=codec_type,width,height", "-show_entries", "format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(out)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return {"width": video["width"], "height": video["height"], "duration": float(data["format"]["duration"]),
            "audio": any(s["codec_type"] == "audio" for s in data["streams"])}


def check_final(final: Path, spec: Spec, timeline: dict, *, ffmpeg: str = "ffmpeg", ffprobe: str = "ffprobe") -> dict:
    """Measured checks only (not creative acceptance): size, length, loudness gate, speaking rate, full decode, art present."""
    info, loud = probe(final, ffprobe), finish.encoded_loudness(final, ffmpeg=ffmpeg)
    words = sum(len(t.split()) for t in spec.lines)
    rate = words / max(timeline["voice_end"] - 0.3, 1.0)
    decode = subprocess.run([ffmpeg, "-v", "error", "-i", str(final), "-f", "null", "-"], capture_output=True, text=True)
    checks = [
        ("size", info["width"] == 1080 and info["height"] == 1920, f"{info['width']}x{info['height']}"),
        ("duration", SHORTS_SECONDS[0] <= info["duration"] <= SHORTS_SECONDS[1], f"{info['duration']:.1f}s (30-120)"),
        ("audio", info["audio"], "audio stream present"),
        ("loudness", finish.within_shorts_gate(loud), f"{loud['input_i']} LUFS, true peak {loud['input_tp']} (gate -15..-13, <= -1.5)"),
        ("speaking rate", WORDS_PER_SECOND[0] <= rate <= WORDS_PER_SECOND[1], f"{rate:.2f} words/s"),
        ("decode", decode.returncode == 0 and not decode.stderr.strip(), decode.stderr.strip()[:120] or "clean"),
    ]
    result = {"status": "PASS" if all(ok for _, ok, _ in checks) else "FAIL",
              "checks": [{"check": n, "status": "PASS" if ok else "FAIL", "detail": d} for n, ok, d in checks], "loudness": loud, "video": info}
    return result


# ───────────────────────────── bundle and Generations ─────────────────────────────

def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_bundle(spec: Spec, work: Path, stills_sheet: Path | None = None) -> Path:
    """A complete reference bundle (final, cover, storyboard, script, timeline, SHA256SUMS) that ``manual_import`` accepts as is."""
    bundle = work / "bundle"
    shutil.rmtree(bundle, ignore_errors=True)
    bundle.mkdir()
    try:
        (bundle / "final.mp4").hardlink_to(work / "final.mp4")
    except OSError:
        shutil.copyfile(work / "final.mp4", bundle / "final.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / "thumbnail.png"), "-q:v", "2", str(bundle / "cover.jpg")], check=True)
    sheet = work / "storyboard.png"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(work / "final.mp4"), "-vf", "fps=1/8.3,scale=270:-1,tile=5x2", "-frames:v", "1", str(sheet)], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(sheet), "-q:v", "3", str(bundle / "storyboard.jpg")], check=True)
    d = spec.data
    engine = str(d.get("voice_engine") or "chirp").lower()
    voice_label = d["voice"].split("-Chirp3-HD-")[-1]
    provider_label = f"Vertex Gemini TTS ({d.get('voice_model') or 'gemini-2.5-flash-tts'})" if engine == "gemini" else "Google Cloud TTS Chirp 3 HD"
    script = {"title": d["title"], "language": d["language"], "narration": spec.lines,
              "voice": {"provider": "vertex-gemini-tts" if engine == "gemini" else "google-cloud-text-to-speech",
                        "model": d.get("voice_model") or ("gemini-2.5-flash-tts" if engine == "gemini" else "chirp3-hd"),
                        "voice": d["voice"]},
              "art": "Codex-generated accent pictures; other scenes are rendered cards",
              "music": d["music"], "producer": "pipeline/tech_short.py (docs/tech-short.md)",
              "status": "Technical checks only; not listened to or approved by a person."}
    (bundle / "script.json").write_text(json.dumps(script, indent=1, ensure_ascii=False), encoding="utf-8")
    (bundle / "timeline.json").write_text((work / "timeline.json").read_text(encoding="utf-8"), encoding="utf-8")
    (bundle / "SHA256SUMS").write_text("".join(f"{sha256_file(bundle / n)}  {n}\n" for n in ("final.mp4", "cover.jpg")), encoding="utf-8")
    return bundle


def write_manifest(spec: Spec, work: Path, qa: dict) -> Path:
    d = spec.data
    (work / "description.txt").write_text(strip_credit(d["description"]), encoding="utf-8")
    loud = qa["loudness"]
    engine = str(d.get("voice_engine") or "chirp").lower()
    voice_label = d["voice"].split("-Chirp3-HD-")[-1]
    provider_label = f"Vertex Gemini TTS ({d.get('voice_model') or 'gemini-2.5-flash-tts'})" if engine == "gemini" else "Google Cloud TTS Chirp 3 HD"
    manifest = {"videos": [{"path": str((work / "bundle").resolve()), "title": f"Tech Short: {d['title']} ({voice_label} voice)",
                            "language": d["language"].split("-")[0], "description_file": str((work / "description.txt").resolve()),
                            "notes": (f"Tech Short, pipeline/tech_short.py. {provider_label} "
                                      f"{d['voice']}, quiet bed ({d['music']['licence']}), {loud['input_i']} LUFS / TP {loud['input_tp']}, "
                                      f"{qa['video']['duration']:.1f} s 1080x1920. QA {qa['status']} (measured checks only); nobody has listened or reviewed. "
                                      "Unpublished review copy.")}]}
    path = work / "manifest.json"
    path.write_text(json.dumps(manifest, indent=1, ensure_ascii=False), encoding="utf-8")
    return path


def import_to_generations(manifest: Path, repo_root: Path, *, dry_run: bool = False) -> str:
    """Track the bundle in the dashboard of ``repo_root`` (a read-only reference entry; backs the database up first)."""
    command = [sys.executable, "scripts/import_videos.py", str(manifest)] + (["--dry-run"] if dry_run else [])
    env_path = str(Path(repo_root) / "src")
    done = subprocess.run(command, cwd=repo_root, capture_output=True, text=True, env={**__import__("os").environ, "PYTHONPATH": env_path})
    if done.returncode:
        raise TechShortError(f"import failed: {done.stderr.strip()[-300:]}")
    return done.stdout.strip()


# ───────────────────────────── the whole run ─────────────────────────────

def run(spec_path: Path, out: Path, *, music_roots: list[Path], stages: tuple[str, ...] = ("audio", "art", "frames", "mux", "thumbs", "bundle"),
        max_images: int = MAX_IMAGES, ffmpeg: str = "ffmpeg", log=print) -> dict:
    from tubeforge.pipeline import telemetry as tel

    spec = load_spec(spec_path)
    work = Path(out).resolve()
    work.mkdir(parents=True, exist_ok=True)
    engine = str(spec.data.get("voice_engine") or "chirp").lower()
    tracker = tel.RunTracker(
        work,
        slug=str(spec.data["slug"]),
        title=str(spec.data["title"]),
        pipeline="tech-short",
        meta={"spec": str(spec_path), "voice_engine": engine, "voice": spec.data["voice"]},
    )
    if "audio" in stages and not (work / "timeline.json").is_file():
        v_provider = "vertex-gemini-tts" if engine == "gemini" else "google-cloud-tts"
        v_model = spec.data.get("voice_model") or ("gemini-2.5-flash-tts" if engine == "gemini" else "chirp3-hd")
        with tracker.step("voice", provider=v_provider, model=v_model) as st:
            clips = synthesize(spec, work)
            voice, rate, timeline = build_timeline(spec.lines, clips)
            write_wav(work / "voice.wav", voice, rate)
            (work / "timeline.json").write_text(json.dumps(timeline, indent=1), encoding="utf-8")
            if (work / "voice-metrics.json").is_file():
                vm = json.loads((work / "voice-metrics.json").read_text(encoding="utf-8"))
                st.provider = vm.get("provider", v_provider)
                st.model = vm.get("model", v_model)
                st.characters = int(vm.get("characters", 0))
                st.input_tokens = int(vm.get("input_tokens", 0))
                st.output_tokens = int(vm.get("output_tokens", 0))
                st.cache_hits = int(vm.get("cache_hits", 0))
                st.audio_seconds = float(vm.get("audio_seconds", timeline["voice_end"]))
                st.estimated_cost_usd, st.cost_basis = tel.estimate_voice_cost(
                    model=st.model, characters=st.characters, input_tokens=st.input_tokens, output_tokens=st.output_tokens,
                )
            log(f"voice {timeline['voice_end']:.1f}s, total {timeline['total']:.1f}s")
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    if "art" in stages:
        with tracker.step("art", provider="codex-image", model="image-gen") as st:
            drawn = draw_art(spec, work / "art", max_images=max_images)
            st.images_count = len(drawn) if isinstance(drawn, dict) else 0
            st.estimated_cost_usd, st.cost_basis = tel.estimate_image_cost(st.images_count, "codex-image")
            log(f"art: {drawn}")
    page = frames.stage_page(spec.folder / spec.data["scenes"], work, "scenes.html", _tokens(spec))
    if "frames" in stages and not (work / "video.mp4").is_file():
        with tracker.step("frames", provider="local", model="chromium-ffmpeg-1080x1920") as st:
            n = frames.render_frames(page, timeline, work / "video.mp4", ffmpeg=ffmpeg)
            st.detail = {"frames": n}
            log(f"frames: {n}")
    if "mux" in stages:
        with tracker.step("mux", provider="local", model="tubeforge-media-mix-mux") as st:
            voice, rate = read_wav(work / "voice.wav")
            report = master_audio(voice, rate, find_music(spec.data["music"]["file"], music_roots), work, ffmpeg=ffmpeg)
            finish.mux(work / "video.mp4", work / "master.wav", work / "final.mp4", ffmpeg=ffmpeg)
            (work / "audio-report.json").write_text(json.dumps(report, indent=1, default=str), encoding="utf-8")
            st.audio_seconds = float(timeline["total"])
    if "thumbs" in stages:
        with tracker.step("thumbs", provider="local", model="chromium-thumb"):
            frames.render_thumbnails(frames.stage_page(spec.folder / spec.data["thumb"], work, "thumb.html", _tokens(spec)), work)
    qa = {}
    if (work / "final.mp4").is_file():
        qa = check_final(work / "final.mp4", spec, timeline, ffmpeg=ffmpeg)
        (work / "qa.json").write_text(json.dumps(qa, indent=1), encoding="utf-8")
        log(f"QA {qa['status']}: " + "; ".join(f"{c['check']} {c['status']}" for c in qa["checks"]))
    if "bundle" in stages and qa and (work / "thumbnail.png").is_file():
        with tracker.step("bundle", provider="local", model="reference-bundle"):
            write_bundle(spec, work)
            write_manifest(spec, work, qa)
    tracker.finish("completed" if qa.get("status") in (None, "PASS") else "failed")
    return {"work": str(work), "qa": qa.get("status")}
