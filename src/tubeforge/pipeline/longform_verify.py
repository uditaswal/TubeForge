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

CONTENT_KINDS = {"code", "term", "bars", "bench", "table", "evidence", "scorecard", "trace", "analogy", "toy", "scale", "formula", "spectrum", "chaos"}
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


def check_teaching_quality(beats: list) -> list[str]:
    """Opt-in editorial checks; deliberately independent of correctness proofs."""
    problems = []
    cards = {"pointer", "compare", "steps", "bullets", "table"}
    intuition = {"analogy", "toy", "scale", "spectrum", "trace"}
    if beats and sum(b.kind in cards for b in beats) / len(beats) > .20:
        problems.append("teaching quality: text cards exceed 20% of scenes")

    def cues(value):
        if isinstance(value, dict):
            return [cue for k, v in value.items() for cue in
                    ((v if isinstance(v, list) else [v]) if k == "at" else cues(v))]
        return [cue for v in value for cue in cues(v)] if isinstance(value, list) else []

    # These arrays are animated by itemT even without explicit word cues.
    animated = {"sketch": ("elements",), "arch": ("nodes",), "trace": ("steps",),
                "analogy": ("mappings",), "toy": ("lanes", "items", "steps"),
                "scale": ("items",), "formula": ("terms",), "spectrum": ("markers",),
                "chaos": ("steps",), "scorecard": ("stamps",), "evidence": ("annotations",),
                "array": ("steps",)}

    def box_labels(b):
        p = b.params
        if b.kind == "arch":
            return [n.get(k, "") for n in p.get("nodes", []) if isinstance(n, dict) for k in ("t", "sub")]
        if b.kind == "chaos":
            return p.get("nodes", [])
        if b.kind == "analogy":
            return [p.get("object", "")] + [m.get(k, "") for m in p.get("mappings", []) if isinstance(m, dict) for k in ("everyday", "technical")]
        if b.kind == "toy":
            if p.get("mode") == "balance":
                return [s.get(k, "") for s in p.get("steps", []) if isinstance(s, dict) for k in ("state", "outcome")]
            if p.get("mode") == "buckets":
                return p.get("buckets", []) + [s.get("label", "") for s in p.get("items", []) if isinstance(s, dict)]
        if b.kind == "trace":
            return [label for s in p.get("steps", []) if isinstance(s, dict) for label in s.get("state", [])]
        return []

    chapters = {int(b.chapter[1:]) for b in beats if re.fullmatch(r"c\d+", b.chapter)}
    final_chapter = max(chapters, default=0)
    for b in beats:
        where = f"{b.chapter} @{b.kind}"
        from tubeforge.pipeline.longform_tech import find_cue
        words = [{"w": word} for word in b.text.split()]
        positions = {find_cue(words, cue, 0) for cue in cues(b.params) if isinstance(cue, str) and cue.strip()}
        positions.discard(None)
        steps = max((len(b.params.get(key, [])) for key in animated.get(b.kind, ())
                     if isinstance(b.params.get(key), list)), default=0)
        if b.kind == "array" and "cells" not in b.params:
            steps = 0
        if len(words) > 80 and max(len(positions), steps) < 2:
            problems.append(f"{where}: more than 80 words need at least two timed reveals")
        for paragraph in getattr(b, "paragraphs", None) or [b.text]:
            sentences = [x for x in re.split(r"[.!?]+", paragraph) if x.strip()]
            if sentences and len(paragraph.split()) / len(sentences) > 22:
                problems.append(f"{where}: average sentence exceeds 22 words in a paragraph")
        # Without its own data these two draw a built-in example that belongs to another episode.
        if b.kind == "array" and "cells" not in b.params:
            problems.append(f"{where}: give the array its own cells and steps")
        if b.kind == "curve" and b.params.get("kind") == "queueing" and not all(b.params.get(k) for k in ("xLabel", "yLabel", "curves")):
            problems.append(f"{where}: give the chart its own axes and lines (xLabel, yLabel, curves)")
        if any(isinstance(label, str) and len(label.split()) > 10 for label in box_labels(b)):
            problems.append(f"{where}: diagram box label exceeds 10 words")
    for number in sorted(chapters - {0, final_chapter}):
        seen = False
        for b in (beat for beat in beats if re.fullmatch(r"c\d+", beat.chapter) and int(beat.chapter[1:]) == number):
            chapter = b.chapter
            if b.kind in intuition:
                seen = True
            if b.kind in {"code", "table"} and not seen:
                problems.append(f"{chapter}: add an intuition scene before @{b.kind}")
                break
    return problems


def check_teaching_scenes(beats: list) -> list[str]:
    """Validate opt-in scene contracts before rendering or spending on voice."""
    problems = []
    kinds = {"sketch", "evidence", "scorecard", "trace", "analogy", "toy", "scale", "formula", "spectrum", "chaos"}
    def issue(b, message):
        problems.append(f"{b.chapter} @{b.kind}: {message}")
    icon_names = {"person", "crowd", "laptop", "browser", "agent", "neural-net", "database", "server", "queue", "coin", "bell", "doc", "notepad", "lock", "cloud", "arrow", "check", "cross"}
    def positions(b, entries):
        for e in entries:
            if not isinstance(e, dict):
                continue
            for key in ("x", "y", "w", "h", "duration", "rotate"):
                value = e.get(key)
                if value is not None and (isinstance(value, bool) or not isinstance(value, (int, float)) or not -10000 < value < 10000 or (key == "duration" and value <= 0)):
                    issue(b, f"invalid {key} in element")
    for i, b in enumerate(beats):
        if b.kind not in kinds:
            continue
        p = b.params
        if b.kind == "sketch":
            if p.get("keep") and (i == 0 or beats[i-1].kind != "sketch" or beats[i-1].chapter != b.chapter):
                issue(b, "keep requires a preceding sketch in the same chapter")
            elements = p.get("elements")
            if not isinstance(elements, list) or not elements:
                issue(b, "elements must be a nonempty list")
            else:
                for e in elements:
                    if not isinstance(e, dict) or e.get("type") not in {"icon", "text", "arrow", "ellipse", "cross", "check"}:
                        issue(b, "unknown sketch element")
                    elif e.get("type") == "icon" and e.get("name") not in icon_names:
                        issue(b, "unknown icon name")
                    elif e.get("type") == "text" and not isinstance(e.get("text"), str):
                        issue(b, "text needs text")
            if isinstance(elements, list):
                positions(b, elements)
        elif b.kind == "evidence":
            if p.get("type") not in {"bar", "line", "quote", "terminal"} or not isinstance(p.get("source"), str) or not p.get("source", "").strip():
                issue(b, "requires type bar, line, quote or terminal and a source")
            if p.get("type") in {"quote", "terminal"} and not isinstance(p.get("text"), str):
                issue(b, "quote and terminal require text")
            if p.get("type") in {"bar", "line"} and (not isinstance(p.get("data"), list) or not p["data"] or any(not isinstance(x, dict) or not isinstance(x.get("label"), str) or not isinstance(x.get("value"), (int, float)) or isinstance(x.get("value"), bool) or not 0 <= x["value"] < 1e100 for x in p["data"])):
                issue(b, "chart data must contain labels and nonnegative finite values")
            if not isinstance(p.get("annotations", []), list) or any(not isinstance(a, dict) or a.get("type") not in {"circle", "underline", "vline", "callout", "arrow"} for a in p.get("annotations", [])):
                issue(b, "unknown annotation")
            if isinstance(p.get("annotations", []), list):
                positions(b, p.get("annotations", []))
        elif b.kind == "scorecard":
            rows, cols, stamps = p.get("rows"), p.get("criteria"), p.get("stamps", [])
            if not isinstance(rows, list) or not rows or not all(isinstance(x, str) for x in rows) or not isinstance(cols, list) or not cols or not all(isinstance(x, str) for x in cols):
                issue(b, "rows and criteria must be nonempty lists of labels")
            elif not isinstance(stamps, list) or any(not isinstance(x, dict) or type(x.get("row")) is not int or type(x.get("col")) is not int or not 0 <= x["row"] < len(rows) or not 0 <= x["col"] < len(cols) or x.get("value") not in {"pass", "fail", "neutral"} for x in stamps):
                issue(b, "invalid stamp row, col or value")
        elif b.kind == "trace":
            lines, steps = p.get("lines"), p.get("steps")
            if not isinstance(lines, list) or not lines or not all(isinstance(x, str) for x in lines):
                issue(b, "lines must be a nonempty list of strings")
            if not isinstance(steps, list) or not steps or not isinstance(lines, list) or any(not isinstance(x, dict) or type(x.get("line")) is not int or not 0 <= x["line"] < len(lines) or not isinstance(x.get("state"), list) or not all(isinstance(v, str) for v in x["state"]) for x in steps):
                issue(b, "steps require a valid zero-based line and a list of state labels")
            fail = p.get("fail")
            if fail is not None and (not isinstance(fail, dict) or not all(isinstance(fail.get(k), str) and fail[k] for k in ("at", "target", "label"))):
                issue(b, "fail requires at, target and label")
        elif b.kind == "analogy":
            mappings = p.get("mappings")
            if not isinstance(p.get("object"), str) or not isinstance(mappings, list) or not 1 <= len(mappings) <= 4 or any(not isinstance(x, dict) or not all(isinstance(x.get(k), str) and x[k] for k in ("everyday", "technical")) for x in mappings):
                issue(b, "object and one to four everyday/technical mappings required")
        elif b.kind == "toy":
            mode = p.get("mode")
            if mode == "lane":
                entries = p.get("lanes")
                if not isinstance(entries, list) or not 1 <= len(entries) <= 4 or any(not isinstance(x, dict) or not all(isinstance(x.get(k), str) and x[k] for k in ("label", "item")) for x in entries):
                    issue(b, "lane needs one to four labeled items")
                elif any("duration" in x and (type(x["duration"]) not in (int, float) or not 0 < x["duration"] < 10000) for x in entries):
                    issue(b, "lane duration must be positive and finite")
            elif mode == "buckets":
                buckets, items = p.get("buckets"), p.get("items")
                if not isinstance(buckets, list) or not 1 <= len(buckets) <= 4 or not all(isinstance(x, str) and x for x in buckets) or not isinstance(items, list) or not items or any(not isinstance(x, dict) or not isinstance(x.get("label"), str) or type(x.get("bucket")) is not int or not 0 <= x["bucket"] < len(buckets) for x in items):
                    issue(b, "buckets need labels and items with valid bucket indices")
            elif mode == "balance":
                steps = p.get("steps")
                if not isinstance(steps, list) or not steps or any(not isinstance(x, dict) or not all(isinstance(x.get(k), str) for k in ("state", "outcome")) or x.get("tone", "grn") not in {"grn", "red"} for x in steps):
                    issue(b, "balance needs state and outcome steps")
            else:
                issue(b, "toy mode must be lane, buckets or balance")
        elif b.kind == "scale":
            items = p.get("items")
            if not isinstance(items, list) or not 2 <= len(items) <= 4 or any(not isinstance(x, dict) or not isinstance(x.get("label"), str) or type(x.get("value")) not in (int, float) or not 0 < x["value"] < 1e100 for x in items):
                issue(b, "scale needs two to four positive finite values and labels")
        elif b.kind == "formula":
            terms = p.get("terms")
            if not isinstance(terms, list) or not 1 <= len(terms) <= 7 or any(not isinstance(x, dict) or not isinstance(x.get("text"), str) or not x["text"] for x in terms):
                issue(b, "formula needs one to seven text terms")
        elif b.kind == "spectrum":
            markers = p.get("markers")
            if not all(isinstance(p.get(k), str) and p[k] for k in ("left", "right")) or not isinstance(markers, list) or any(not isinstance(x, dict) or not isinstance(x.get("label"), str) or type(x.get("position")) not in (int, float) or not 0 <= x["position"] <= 100 for x in markers):
                issue(b, "spectrum needs endpoints and markers at positions from 0 to 100")
        elif b.kind == "chaos":
            nodes, steps = p.get("nodes"), p.get("steps")
            if not isinstance(nodes, list) or not 1 <= len(nodes) <= 5 or not all(isinstance(x, str) and x for x in nodes) or not isinstance(steps, list) or not steps or any(not isinstance(x, dict) or type(x.get("node")) is not int or not 0 <= x["node"] < len(nodes) or not isinstance(x.get("label"), str) or type(x.get("fail", False)) is not bool for x in steps):
                issue(b, "chaos needs nodes and steps with valid node indices")
        def cues(node):
            if isinstance(node, dict):
                for key, value in node.items():
                    if key == "at":
                        values = value if isinstance(value, list) else [value]
                        from tubeforge.pipeline.longform_tech import _norm
                        words = [_norm(w) for w in b.text.split()]
                        if any(not isinstance(v, str) or not _norm(v.split()[0] if v.split() else "") or not any(w.startswith(_norm(v.split()[0])) or (_norm(v.split()[0]).startswith(w) and len(w) >= 4) for w in words if w) for v in values):
                            issue(b, "at cue must match a spoken word")
                    else:
                        cues(value)
            elif isinstance(node, list):
                for value in node:
                    cues(value)
        cues(p)
    return problems


def check_content(beats: list, folder: Path, notes: list[str] | None = None) -> list[str]:
    """Facts, code and structure. Blocks voice (paid) and the frame render."""
    from tubeforge.media.speech_text import CHIRP_TECH_ABBREVIATIONS

    folder, problems = Path(folder), []
    if folder.name not in _LEGACY_VARIETY_EXEMPT:
        problems.extend(check_visual_variety(beats))
    spec_path = folder / "spec.json"
    if spec_path.exists() and json.loads(spec_path.read_text(encoding="utf-8")).get("teaching_quality") is True:
        problems.extend(check_teaching_quality(beats))
    problems.extend(check_teaching_scenes(beats))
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


LANE_SETTLE_S = 3.0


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
    # A bar counts up after its cue word: cued in the last moments of a scene, it ends on a number that is not the measured one.
    for scene in timeline.get("scenes", []):
        if scene.get("kind") != "lanes":
            continue
        length_s = scene["b"] - scene["a"]
        for entry in (scene.get("p") or {}).get("entries", []):
            if entry.get("_t", 0) > length_s - LANE_SETTLE_S:
                problems.append(f"chart bar {entry.get('name')!r} starts {length_s - entry['_t']:.1f} s before its scene ends: cue it on an earlier word")
    return problems
