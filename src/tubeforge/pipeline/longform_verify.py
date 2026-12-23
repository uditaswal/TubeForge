"""The correctness gate for long-form videos (docs/longform-tech.md, "Correctness gate").

A scene that shows code, a table, a chart or a figure, or that promises something is safe, needs a PROOF in
``config/longform-tech/<slug>/proofs.py``. A proof is bound to a hash of the scene's on-screen content and narration, so any edit
makes it stale. Code proofs must execute the code that is on screen, not a copy of it. There is no skip flag.
"""
from __future__ import annotations

import hashlib
import json
import re
import runpy
from pathlib import Path

CONTENT_KINDS = {"code", "term", "bars", "bench", "table"}
_NUMBER = re.compile(r"\d{2,}|\d\s?(%|bytes|minutes?|hours?)\b")
_PRESENTATION = {"at", "sfx", "_t", "_ts", "pulse", "tone", "tones", "x", "y", "w"}
_FIGURE = re.compile(
    r"\b(percent|bytes?|nanoseconds?|microseconds?|milliseconds?|per second|requests a second|a hundred and \w+|"
    r"twenty (ten|seventeen|twenty[- ]?\w*)|minutes?|hours?|pods?|trillion|million|thousands?)\b", re.I)
_PROMISE = re.compile(r"\b(only one|never charg\w+|never double|cannot be booked|does not take (us|you) down|so one can fail)\b", re.I)
_PLACEHOLDER = re.compile(r"\b[A-Z][A-Z_]{3,}_(TO_ADD|HERE|TBD)\b|\bTODO\b|\bTBD\b|\bFIXME\b|example\.com")
_HYPHENATED_ACRONYM = re.compile(r"\b(?:[A-Z]-){1,5}[A-Z]\b")
_AI_SLOP_PHRASES = re.compile(
    r"\b(in today'?s fast[- ]paced world|let'?s dive (right )?in|game[- ]changer|without further ado|"
    r"buckle up|in this video,? we will explore|unlock the power of)\b",
    re.I,
)
_PLAIN_CARD_KINDS = frozenset({"bullets", "steps", "compare"})
_LEGACY_VARIETY_EXEMPT = frozenset({"dsa-day01", "system-design"})
_LINK_WORDS = re.compile(r"\b(in the description|pinned comment)\b", re.I)
SPEAKERS = {"you", "ai", "infra"}


def _content(value):
    if isinstance(value, dict):
        return {k: _content(v) for k, v in value.items() if k not in _PRESENTATION}
    return [_content(v) for v in value] if isinstance(value, list) else value


def scene_hash(beat) -> str:
    blob = json.dumps([beat.kind, _content(beat.params), beat.text], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode()).hexdigest()[:10]


def _words(value) -> list[str]:
    if isinstance(value, dict):
        return [w for v in value.values() for w in _words(v)]
    if isinstance(value, list):
        return [w for v in value for w in _words(v)]
    return [value] if isinstance(value, str) else []


def needs_proof(beat) -> str:
    """Why this scene needs a proof, or an empty string."""
    if beat.kind in CONTENT_KINDS:
        return f"shows {beat.kind}"
    screen = " | ".join(_words(_content(beat.params)))
    if _NUMBER.search(screen):
        return "figures on screen"
    if _FIGURE.search(beat.text):
        return "figures in the narration"
    if _PROMISE.search(beat.text) or _PROMISE.search(screen):
        return "a safety claim"
    return ""


class Scene:
    """What a proof receives: the real on-screen content and narration."""

    def __init__(self, beat, folder: Path):
        self.beat, self.folder = beat, folder
        self.p, self.said = beat.params, beat.text
        self.screen = json.dumps(_content(beat.params), ensure_ascii=False)
        self.ran_code, self.reason = False, ""

    def code(self) -> str:
        """The on-screen code, without the printed-output lines (``-> ...``)."""
        lines = [line if isinstance(line, str) else line.get("cmd", line.get("out", "")) for line in self.p["lines"]]
        return "\n".join(x for x in lines if not x.startswith("->"))

    def illustrative(self, reason: str) -> None:
        """No outside fact to check (a made-up example or plain advice). The reason is listed in the report."""
        assert len(reason) > 15, "say why there is nothing to check"
        self.reason = reason

    def run(self, namespace: dict | None = None) -> dict:
        """Execute the code shown on screen inside ``namespace`` (the proof supplies the fakes) and return the namespace."""
        space = dict(namespace or {})
        exec(compile(self.code(), f"<on-screen {self.beat.chapter}>", "exec"), space)  # our own checked-in script
        self.ran_code = True
        return space

    def shows(self, *texts: str) -> None:
        for text in texts:
            assert text in self.screen, f"the screen does not show {text!r}"

    def says(self, *texts: str) -> None:
        for text in texts:
            assert text.lower() in self.said.lower(), f"the narration does not say {text!r}"

    def sourced(self, *needles: str) -> None:
        """Each needle (a URL or an exact phrase) must be in this video's research.md."""
        notes = (self.folder / "research.md").read_text(encoding="utf-8")
        for needle in needles:
            assert needle in notes, f"research.md has no {needle!r}"


def load_proofs(folder: Path) -> dict:
    path = Path(folder) / "proofs.py"
    if not path.is_file():
        return {}
    registry: dict[str, object] = {}

    def proof(*hashes):
        def add(fn):
            for h in hashes:
                registry[h] = fn
            return fn
        return add

    runpy.run_path(str(path), init_globals={"proof": proof})
    return registry


def check_visual_variety(beats: list, *, max_plain_share: float = 0.35, min_distinct_kinds: int = 4) -> list[str]:
    """Guard against cookie-cutter bullet slideshows and generic AI-slop phrasing (YPP originality hygiene)."""
    problems: list[str] = []
    for b in beats:
        hit = _AI_SLOP_PHRASES.search(b.text)
        if hit:
            problems.append(f"{b.chapter} @{b.kind}: generic AI-cliché phrase {hit.group(0)!r} in narration; rewrite in concrete engineering prose")
    if len(beats) < 8:
        return problems
    plain_count = sum(1 for b in beats if b.kind in _PLAIN_CARD_KINDS)
    share = plain_count / len(beats)
    if share > max_plain_share:
        problems.append(
            f"visual variety: {plain_count}/{len(beats)} scenes ({share:.0%}) are plain text cards ({', '.join(sorted(_PLAIN_CARD_KINDS))}); "
            f"keep <= {max_plain_share:.0%} by mixing @arch, @code/@langs, @bench/@bars/@table, @term, or @chat"
        )
    distinct = {b.kind for b in beats}
    if len(distinct) < min_distinct_kinds:
        problems.append(
            f"visual variety: only {len(distinct)} distinct scene kinds ({sorted(distinct)}); "
            f"use at least {min_distinct_kinds} distinct kinds to avoid repetitive slideshow pacing"
        )
    return problems


def check_content(beats: list, folder: Path, notes: list[str] | None = None) -> list[str]:
    """Facts, code and structure. Blocks voice (paid) and the frame render."""
    from tubeforge.media.speech_text import CHIRP_TECH_ABBREVIATIONS

    folder, problems = Path(folder), []
    if folder.name not in _LEGACY_VARIETY_EXEMPT:
        problems.extend(check_visual_variety(beats))
    registry = load_proofs(folder)
    for b in beats:
        where = f"{b.chapter} @{b.kind} [{scene_hash(b)}] {str(b.params.get('h', ''))[:50]}"
        screen_text = " ".join(_words(_content(b.params)))
        for match in _HYPHENATED_ACRONYM.finditer(screen_text):
            joined = match.group(0).replace("-", "")
            if joined in CHIRP_TECH_ABBREVIATIONS:
                problems.append(
                    f"{where}: hyphenated acronym {match.group(0)!r} in on-screen graphics; "
                    f"write {joined!r} normally (English Chirp 3 HD spaces it automatically at TTS time)"
                )
        if b.kind == "table":
            if "cols" in b.params:
                problems.append(f"{where}: @table uses 'cols' instead of 'head' (header and extra columns would be silently dropped)")
            elif b.params.get("head"):
                widths = {len(r) for r in b.params["rows"]}
                if len(widths) != 1 or widths.pop() - len(b.params["head"]) not in (0, 1):
                    problems.append(f"{where}: table headings and rows have different column counts")
            elif any(len(r) > 3 for r in b.params.get("rows", [])):
                problems.append(f"{where}: @table without 'head' only renders 3 columns; add 'head' for wider tables")
        if b.kind == "arch":
            for node in b.params.get("nodes", []):
                if isinstance(node, dict) and "s" in node and "sub" not in node:
                    problems.append(f"{where}: @arch node {node.get('id')!r} uses 's' instead of 'sub' (subtitle would be silently dropped)")
            for edge in b.params.get("edges", []):
                if not isinstance(edge, dict) or "a" not in edge or "b" not in edge:
                    problems.append(f"{where}: @arch edge {edge!r} must be a dict with 'a' and 'b' keys (non-dict edges are silently dropped)")
        if b.kind == "chat":
            for msg in b.params.get("msgs", []):
                if msg.get("who") not in SPEAKERS:
                    problems.append(f"{where}: unknown chat speaker {msg.get('who')!r}")
        reason = needs_proof(b)
        if not reason:
            continue
        fn = registry.get(scene_hash(b))
        if fn is None:
            problems.append(f"{where}: no proof for this exact content ({reason})")
            continue
        scene = Scene(b, folder)
        try:
            fn(scene)
        except Exception as error:  # a proof that raises anything is a failed proof
            problems.append(f"{where}: PROOF FAILED: {type(error).__name__}: {error}")
            continue
        if b.kind in {"code", "term"} and not scene.ran_code:
            problems.append(f"{where}: the proof never ran the code on screen")
        elif scene.reason and notes is not None:
            notes.append(f"{where}: {scene.reason}")
    return problems


def check_publish(beats: list, spec: dict, description: str) -> list[str]:
    """What the viewer gets around the video. Blocks the description stage."""
    problems = [f"description: unfilled placeholder {m.group(0)!r}" for m in _PLACEHOLDER.finditer(description)]
    links = spec.get("youtube", {}).get("links", [])
    for link in links:
        if link["url"] not in description:
            problems.append(f"description: the link for {link['promise']!r} is missing")
    for b in beats:
        for sentence in re.split(r"(?<=[.?!])\s+", b.text):
            if _LINK_WORDS.search(sentence) and not any(l["promise"].lower() in sentence.lower() for l in links):
                problems.append(f"{b.chapter}: the voice promises a link that spec.youtube.links does not provide: {sentence!r}")
    return problems


_WORD_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}
_DURATION = re.compile(r"\bin (\d+|two|three|four|five|six|ten) minutes\b", re.I)


def check_timed(beats: list, timeline: dict) -> list[str]:
    """"... in four minutes" must be true of the chapter that says it. Needs measured times, so it runs before the frame render."""
    marks = [c["t"] for c in timeline["chapters"]] + [timeline["total"]]
    length = {c["title"]: marks[i + 1] - marks[i] for i, c in enumerate(timeline["chapters"])}
    problems = []
    for b in beats:
        for found in _DURATION.finditer(f"{b.chapter_title}. {b.text}"):
            claimed = _WORD_NUMBERS.get(found.group(1).lower()) or int(found.group(1))
            actual = length.get(b.chapter_title)
            if actual and not 0.65 * claimed * 60 <= actual <= 1.35 * claimed * 60:
                message = f"{b.chapter}: says {found.group(0)!r} but the chapter lasts {actual / 60:.1f} minutes"
                if message not in problems:
                    problems.append(message)
    return problems
