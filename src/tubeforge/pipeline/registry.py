"""Every video pipeline TubeForge has, in one list: what it makes, how a job selects it, and which shared stages it uses.

Rule (``AGENTS.md``, "One production spine"): a new look is a new *renderer* entry here that reuses the shared stages in
``tubeforge.media``. It never copies voice, word timing, mixing, mastering or finishing code.

The registry describes and routes; it does not run anything. ``for_request`` replaces the scattered
``prompt_version == "m6-content-kahani-v1"`` and ``production_mode == "source_clip"`` comparisons.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

KAHANI_PROMPT = "m6-content-kahani-v1"
LONG_FORM_PROMPT = "m6-content-long-v1"
STORY_PROMPT = "m6-content-v8"
ILLUSTRATED_PROMPT = "m6-content-illustrated-v1"

# Shared stage names (see tubeforge.media and the shared pipeline modules)
VOICE = "voice"                # the one speech path, see VOICE_PATH
VOICE_PATH = "media.speech_text (clean, spoken form, chunks) → media.speech (Speaker) → media.voice (one Kokoro engine); Piper fallback and optional Google sit behind it"
WORD_TIMING = "word timing"    # media.word_timing (Hindi, multilingual) or pipeline.alignment (English Story)
MIX = "mix"                    # media.mix / media.mastering
MASTER = "master"              # media.mastering two-pass, Shorts gate -15..-13 LUFS, TP <= -1.5
FINISH = "finish"              # media.finish mux, encoded gate, thumbnail
QA = "qa"                      # .agents/skills/om-video-quality/qa_check.py
REVIEW = "day review"
PUBLISH = "publishing"


@dataclass(frozen=True)
class PipelineSpec:
    key: str
    label: str
    kind: str                    # "short" | "long" | "clip"
    aspect: str
    languages: tuple[str, ...]
    renderer: str                # module that draws the picture
    entry: str                   # where a job enters
    selected_by: str             # what on the request picks it, in plain words
    status: str                  # "production" | "implemented" | "script only" | "cli only" | "retired"
    selectable: bool             # can a new job choose it today
    shared_stages: tuple[str, ...]
    own_stages: tuple[str, ...] = ()
    notes: str = ""
    batch_profile: str | None = None  # the Batch plans / series ``profile`` value that selects it (None: not batchable)

    def as_dict(self) -> dict:
        return asdict(self)


PIPELINES: tuple[PipelineSpec, ...] = (
    PipelineSpec(
        "story", "Story Short", "short", "9:16", ("en",), "rendering/shorts (Story + Classic looks, HyperFrames)",
        "pipeline/orchestrator.py → pipeline/reference_short.py", f"prompt {STORY_PROMPT}; video_style story or classic",
        "production", True, (VOICE, WORD_TIMING, MIX, MASTER, QA, REVIEW, PUBLISH),
        ("scene plates", "sound effects", "encode with burned captions"),
        "The approved Shorts look. Classic is a look inside this renderer, not the retired 16:9 format.", "standard"),
    PipelineSpec(
        "kahani", "Kahani Short", "short", "9:16", ("hi",), "rendering/kahani (React/SVG reel via HyperFrames)",
        "pipeline/orchestrator.py → pipeline/kahani_local.py → pipeline/kahani_short.py", f"prompt {KAHANI_PROMPT}",
        "implemented", True, (VOICE, WORD_TIMING, MIX, MASTER, FINISH, REVIEW, PUBLISH),
        ("Hindi caption chunks", "reel beats"),
        "Hindi story Shorts (Mahabharat, Ramayan, history). The Dharma Darpan look belongs here as a reel template.", "kahani"),
    PipelineSpec(
        "illustrated", "Illustrated Cuts Short", "short", "9:16", ("hi",), "rendering/illustrated (still per beat, ffmpeg cuts every ~2.4 s)",
        "pipeline/illustrated_short.py (CLI scripts/illustrated_make.py)", f"prompt {ILLUSTRATED_PROMPT}; style preset with visual_style illustrated-cuts",
        "implemented", True, (VOICE, MIX, MASTER, FINISH, QA, REVIEW, PUBLISH),
        ("illustrated stills", "shot planner", "Hinglish phrase captions", "audio preset (cues, SFX per cut, music arc)"),
        "An additional look for story Shorts (Mahabharat, Ramayan, history). Audio comes from a named preset in config/audio-presets.json; "
        "the standard preset is the plain spine mix. Runs as a dashboard Batch short (profile illustrated) through pipeline/illustrated_local.py.", "illustrated"),
    PipelineSpec(
        "tech", "Tech Short (spec to Short)", "short", "9:16", ("en",), "rendering/tech (HTML scenes drawn frame by frame in Chromium)",
        "pipeline/tech_short.py (CLI scripts/tech_short/make_short.py); the finished Short is imported into Generations as a read-only review entry",
        "a reviewed spec in config/tech-shorts/", "cli only", False,
        (VOICE, MIX, MASTER, FINISH, QA, REVIEW), ("Chirp 3 HD line voice (Cloud Text-to-Speech)", "Codex accent pictures", "declarative scene page", "estimated word timing"),
        "Turns a long tech video's main idea into a 60-90 s Short. Not a dashboard job yet: it needs a writer prompt and a Batch profile first. docs/tech-short.md."),
    PipelineSpec(
        "docu", "Docu (long form)", "long", "16:9 or 9:16", ("en", "hi"), "docu/ (image shots, Ken Burns, ASS captions)",
        "scripts/docu_make.py (not yet a dashboard job)", "command line only", "cli only", False,
        (VOICE, WORD_TIMING, MIX, MASTER), ("image collection", "shot timeline", "chapter stamps", "mux with burned captions"),
        "The renderer long-form videos will use. Not reachable from the dashboard yet: landscape rendering is frozen."),
    PipelineSpec(
        "long-form", "Long-form script", "long", "16:9", ("en",), "none yet (Docu is the planned renderer)",
        "long_form/service.py (own job table)", f"prompt {LONG_FORM_PROMPT}", "script only", True,
        (REVIEW,), ("source grounding", "chapter admission", "receipts"),
        "Produces a reviewed script. Rendering it through Docu is a separate, frozen phase (LF3)."),
    PipelineSpec(
        "clips", "Clips", "clip", "9:16", ("en", "hi"), "clips/ (self-contained engine)",
        "pipeline/orchestrator.py → pipeline/clip_runs.py", "production_mode source_clip", "implemented", True,
        (QA, REVIEW, PUBLISH), ("transcription", "reframing", "captions", "loudness"),
        "Cuts existing footage. Its media code stays inside the engine on purpose (package boundary rule)."),
    PipelineSpec(
        "live-clips", "Live clips", "clip", "9:16", ("en", "hi"), "live_clips/ + clips/ engine",
        "live_clips/jobs.py (recorder service)", "a watched live stream", "implemented", True,
        (REVIEW,), ("recording", "chat signals", "assembly"),
        "Records live streams and hands moments to the clips engine."),
    PipelineSpec(
        "legacy-boxes", "Retired 16:9 boxes (v1–v7)", "short", "16:9", ("en",),
        "rendering/preview.py + rendering/animated_*.py", "pipeline/orchestrator.py (old jobs only)",
        "prompt m6-content-v1 … v7", "retired", False, (VOICE,), ("narration segments", "ASS captions", "card animations"),
        "No new job can start with these formats; old jobs stay viewable. Removal is a separate, approved step."),
)

BY_KEY = {spec.key: spec for spec in PIPELINES}


def spec(key: str) -> PipelineSpec:
    return BY_KEY[key]


def key_for(*, prompt_version: str | None, production_mode: str | None = None, retired: frozenset[str] | tuple = ()) -> str:
    """Which pipeline a request belongs to. Unknown prompt versions are Story (the default preset)."""
    if production_mode == "source_clip":
        return "clips"
    if prompt_version == KAHANI_PROMPT:
        return "kahani"
    if prompt_version == LONG_FORM_PROMPT:
        return "long-form"
    if prompt_version == ILLUSTRATED_PROMPT:
        return "illustrated"
    if prompt_version in retired:
        return "legacy-boxes"
    return "story"


def for_request(request, *, retired: frozenset[str] | tuple = ()) -> PipelineSpec:
    return BY_KEY[key_for(prompt_version=getattr(request, "prompt_version", None),
                          production_mode=getattr(request, "production_mode", None), retired=retired)]


def is_kahani(request) -> bool:
    return getattr(request, "prompt_version", None) == KAHANI_PROMPT


def is_illustrated(request) -> bool:
    return getattr(request, "prompt_version", None) == ILLUSTRATED_PROMPT


def is_local_reel(request) -> bool:
    """Kahani and Illustrated Cuts jobs share the local-producer lifecycle (plan checkpoint, staged render, KAHANI_RENDERING)."""
    return is_kahani(request) or is_illustrated(request)


def batch_profiles() -> tuple[str, ...]:
    """The ``profile`` values a Batch plans short (or a series profile) may use, in registry order."""
    return tuple(item.batch_profile for item in PIPELINES if item.batch_profile and item.selectable)


def for_batch_profile(name: str | None) -> PipelineSpec:
    """The pipeline a batch/series ``profile`` selects; ``None`` is the default Story pipeline."""
    for item in PIPELINES:
        if item.batch_profile == (name or "standard"):
            return item
    raise KeyError(f"unknown batch profile {name!r}; choose one of {batch_profiles()}")


def summary() -> dict:
    """The dashboard payload: every pipeline, and for each shared stage which pipelines use it."""
    stages: dict[str, list[str]] = {}
    for item in PIPELINES:
        for stage in item.shared_stages:
            stages.setdefault(stage, []).append(item.key)
    return {"pipelines": [item.as_dict() for item in PIPELINES], "shared_stages": stages,
            "rule": "A new look is a renderer entry that reuses the shared stages; it never copies them."}
