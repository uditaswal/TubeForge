"""Virality craft score for a narrated story script: structure the research says short-form viewers reward. Advisory, never a gate.

What it is: seven deterministic checks on the script's own words (a question hook, a short hook, the hook answered at the end, a
mid-story turn, short sentences, a question for the viewer, a follow invitation). What it is not: a prediction of views. Instagram's
own statement (Mosseri, Jan 2025) names watch time, likes and sends as the top ranking signals; the structural advice here (open with
one question, answer it with its own words, end on one audience question, invite the follow) is creator guidance and anecdote, so
treat each point as a hypothesis to compare with your own retention curves. Notes: ``docs/virality-research.md``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

_SENTENCE = re.compile(r"(?<=[।?!.…])\s+")
_WORD = re.compile(r"[\wऀ-ॿ]+(?:[-'][\wऀ-ॿ]+)*", re.UNICODE)
_QUESTION_WORDS = ("क्यों", "कैसे", "क्या", "कौन", "कब", "कहाँ", "कहां", "किसने", "कितने", "why", "how", "what", "who", "when")
_STOP = frozenset("""का की के में से ने को पर और है हैं था थे थी भी तो ही कि जो यह वह इस उस एक नहीं लिया लिए हुआ हुए गया गई गए कर करना
यानी फिर तब जब कोई सब सारे सारी अपने अपना उन्हें उन्होंने उन्हीं इसका इसकी इसके उसका उसकी उसके ऐसे जैसे बाद वे वो हम तुम आप न या तक भर बजाय
the a an of to in is was and or that this it for on with as by""".split())
_TURN = ("लेकिन", "मगर", "परंतु", "तभी", "अचानक", "but", "however", "suddenly")
_AUDIENCE = ("आप", "आपको", "आपके", "आपका", "तुम", "तुम्हें", "कमेंट", "बताइए", "बताओ", "बताएं", "you", "comment")
_FOLLOW = ("फॉलो", "फ़ॉलो", "फोलो", "follow", "सब्सक्राइब", "subscribe")
_DAILY = ("रोज़", "रोज", "हर दिन", "हर रोज़", "हर रोज", "daily", "हर सुबह", "हर शाम", "कहानी", "kahani")
THRESHOLD = 60   # below this the report lists what to change; nothing rejects a script for it


@dataclass(frozen=True)
class Signal:
    name: str
    points: int
    max_points: int
    advice: str

    @property
    def met(self) -> bool:
        return self.points >= self.max_points


@dataclass(frozen=True)
class ViralityReport:
    total: int
    signals: tuple[Signal, ...] = field(default_factory=tuple)
    note: str = ("Structural craft score from the script's words (hook, payoff, turn, pace, viewer question, follow invitation). "
                 "It does not predict views; compare it with real retention and sends.")

    @property
    def advice(self) -> list[str]:
        return [f"{s.name} ({s.points}/{s.max_points}): {s.advice}" for s in self.signals if not s.met]

    def as_dict(self) -> dict:
        return {"total": self.total, "threshold": THRESHOLD, "signals": [{"name": s.name, "points": s.points, "max": s.max_points, "met": s.met, "advice": s.advice}
                                                                       for s in self.signals], "note": self.note}


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCE.split(text.strip()) if part.strip()]


def _words(text: str) -> list[str]:
    return _WORD.findall(text)


def _content(text: str) -> set[str]:
    return {w.casefold() for w in _words(text) if w.casefold() not in _STOP and len(w) > 1}


def _has(text: str, needles: tuple[str, ...]) -> bool:
    lowered = text.casefold()
    return any(n.casefold() in lowered for n in needles)


def score_narrations(scenes: list[str]) -> ViralityReport:
    """Score the scenes' narration in order. An empty script scores 0."""
    scenes = [s for s in scenes if s and s.strip()]
    if not scenes:
        return ViralityReport(0, ())
    hook = _sentences(scenes[0])[0]
    hook_words = len(_words(hook))
    last_two = " ".join(scenes[-2:])
    last = scenes[-1]
    middle = " ".join(scenes[2:-1]) if len(scenes) > 3 else " ".join(scenes[1:])
    all_sentences = [s for text in scenes for s in _sentences(text)]
    average = sum(len(_words(s)) for s in all_sentences) / max(1, len(all_sentences))
    overlap = len(_content(hook) & _content(last_two))
    asks_viewer = "?" in last_two and _has(last_two, _AUDIENCE)
    follow, daily = _has(last, _FOLLOW), _has(last, _DAILY)
    signals = (
        Signal("question hook", 20 if ("?" in hook or _has(hook, _QUESTION_WORDS)) else 0, 20,
               "open scene 1 with one question the viewer wants answered"),
        Signal("short hook", 10 if hook_words <= 14 else 5 if hook_words <= 18 else 0, 10,
               f"the opening sentence has {hook_words} words; aim for 14 or fewer so it lands in about three seconds"),
        Signal("hook answered at the end", 20 if overlap >= 2 else 10 if overlap == 1 else 0, 20,
               "the last scenes should answer the opening question using its own key words"),
        Signal("a turn in the middle", 10 if _has(middle, _TURN) else 0, 10,
               "add one turn (but, suddenly) in the middle so the story is not a straight line"),
        Signal("short sentences", 10 if average <= 12 else 5 if average <= 16 else 0, 10,
               f"sentences average {average:.1f} words; aim for 12 or fewer"),
        Signal("question for the viewer", 15 if asks_viewer else 0, 15,
               "end with one concrete question to the viewer (comment or send) about the story"),
        Signal("follow invitation", 15 if (follow and daily) else 7 if follow else 0, 15,
               "close with one line inviting the viewer to follow for a daily kahani"),
    )
    return ViralityReport(sum(s.points for s in signals), signals)


def score_plan(plan) -> ViralityReport:
    """Score a Kahani plan (``scenes[i].narration``)."""
    return score_narrations([scene.narration for scene in plan.scenes])


VIRALITY_BRIEF = """VIRALITY CRAFT (advisory; the answer, facts and respect rules above always win)
- Scene 1 opens with ONE question the viewer wants answered, in 14 words or fewer, no greeting.
- Hold the answer back. Put one turn (लेकिन / तभी / अचानक) in the middle scenes.
- The last scenes answer the opening question using its own key words, so the viewer feels it closed.
- Keep sentences short: 12 words on average, never more than 20.
- The final scene ends with ONE concrete question to the viewer about the story (something they will want to answer in the comments or send to a friend), then ONE short line inviting them to follow for a daily kahani.
- Do not promise a next part unless NEXT_PART_QUEUED is true. Do not imitate any real creator's lines.
These are hypotheses from creator guidance, not guarantees; the application scores the finished script on them and records the result."""
