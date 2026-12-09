"""YouTube-quiz drafts for a long-form video (docs/youtube-quizzes-research.md, tasks T2/T3). Quizzes are entered by hand in Studio: there is no API.

``quiz.json`` next to ``spec.json``: ``{"quizzes": [{"at": "<spoken phrase>", "q": "...", "a": ["..", ".."], "correct": 0, "why": "...", "src": "..."}]}``.
``at`` is the phrase in which the narration gives the answer; the quiz is placed a few seconds after its last word. The limits below are
conservative guesses until the operator confirms them in Studio (T1) and are enforced here so a draft never needs shortening later.
"""
from __future__ import annotations

import re

LIMITS = {"question": 100, "answer": 60, "explanation": 150, "min_quizzes": 4, "max_quizzes": 6, "min_answers": 2, "max_answers": 4}
FIRST_SAFE_SECONDS = 30.0   # never in the first 30 s
LAST_SAFE_SECONDS = 30.0    # none in the last 30 s
DELAY_SECONDS = 3.5         # shown a moment after the answer was spoken


class QuizError(ValueError):
    pass


def _tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower())


def locate(words: list[dict], phrase: str, after: float = 0.0) -> float:
    """End time (s) of the first occurrence of ``phrase`` in the aligned words, searching from ``after`` seconds."""
    want = _tokens(phrase)
    have = [(_tokens(w["w"]), w) for w in words]
    flat = [(tok, w) for toks, w in have for tok in toks]
    for i in range(len(flat) - len(want) + 1):
        if flat[i][1]["s"] >= after and [t for t, _ in flat[i:i + len(want)]] == want:
            return float(flat[i + len(want) - 1][1]["e"])
    raise QuizError(f"phrase not found in the narration: {phrase!r}")


def validate(quizzes: list[dict]) -> None:
    if not LIMITS["min_quizzes"] <= len(quizzes) <= LIMITS["max_quizzes"]:
        raise QuizError(f"{len(quizzes)} quizzes; need {LIMITS['min_quizzes']}-{LIMITS['max_quizzes']}")
    for n, quiz in enumerate(quizzes, 1):
        where = f"quiz {n}"
        if not LIMITS["min_answers"] <= len(quiz.get("a", [])) <= LIMITS["max_answers"]:
            raise QuizError(f"{where}: need {LIMITS['min_answers']}-{LIMITS['max_answers']} answers")
        if not isinstance(quiz.get("correct"), int) or not 0 <= quiz["correct"] < len(quiz["a"]):
            raise QuizError(f"{where}: 'correct' must index exactly one answer")
        if len(quiz.get("q", "")) > LIMITS["question"] or not quiz.get("q"):
            raise QuizError(f"{where}: question over {LIMITS['question']} characters or empty")
        if any(len(a) > LIMITS["answer"] or not a for a in quiz["a"]):
            raise QuizError(f"{where}: an answer is over {LIMITS['answer']} characters or empty")
        if len(set(a.lower() for a in quiz["a"])) != len(quiz["a"]):
            raise QuizError(f"{where}: duplicate answers")
        if len(quiz.get("why", "")) > LIMITS["explanation"] or not quiz.get("why"):
            raise QuizError(f"{where}: explanation over {LIMITS['explanation']} characters or empty")
        if not quiz.get("src") or not quiz.get("at"):
            raise QuizError(f"{where}: needs 'src' (where the fact comes from) and 'at' (the phrase that gives the answer)")
        for field in [quiz["q"], quiz["why"], *quiz["a"]]:
            if re.search(r"https?://|[\U0001F300-\U0001FAFF☀-➿]", field):
                raise QuizError(f"{where}: plain text only (no links or emoji)")


def resolve(quizzes: list[dict], words: list[dict], total: float, voice_end: float | None = None) -> list[dict]:
    """Validate, then give every quiz its time. Sorted by time; times are at least ``FIRST_SAFE_SECONDS`` in and ``LAST_SAFE_SECONDS`` before the end."""
    validate(quizzes)
    end = voice_end if voice_end is not None else total
    placed = []
    for quiz in quizzes:
        at = locate(words, quiz["at"]) + DELAY_SECONDS
        if at < FIRST_SAFE_SECONDS or at > end - LAST_SAFE_SECONDS:
            raise QuizError(f"{quiz['q']!r} lands at {at:.0f}s, outside the safe window ({FIRST_SAFE_SECONDS:.0f}-{end - LAST_SAFE_SECONDS:.0f}s)")
        placed.append({**quiz, "t": round(at, 1)})
    placed.sort(key=lambda item: item["t"])
    if any(b["t"] - a["t"] < 20 for a, b in zip(placed, placed[1:])):
        raise QuizError("two quizzes less than 20 s apart")
    return placed


def stamp(t: float) -> str:
    t = int(t)
    return f"{t // 3600}:{t // 60 % 60:02d}:{t % 60:02d}" if t >= 3600 else f"{t // 60}:{t % 60:02d}"


def markdown(title: str, placed: list[dict]) -> str:
    out = [f"# Quizzes for: {title}", "",
           "Enter these by hand in YouTube Studio (Content > the video > Editor > Quizzes). There is no API. Limits used here are conservative guesses until you confirm them in Studio.", ""]
    for n, quiz in enumerate(placed, 1):
        out += [f"## Quiz {n} at {stamp(quiz['t'])}", f"Question: {quiz['q']}"]
        out += [f"- {'[correct] ' if i == quiz['correct'] else ''}{answer}" for i, answer in enumerate(quiz["a"])]
        out += [f"Explanation: {quiz['why']}", f"Source: {quiz['src']}", ""]
    return "\n".join(out)


def csv_text(placed: list[dict]) -> str:
    """Spreadsheet view for typing the quizzes into Studio: time, question, one column per answer, which is correct, explanation, source.
    YouTube Studio has no quiz import (checked 10 Dec 2026), so this is for reading and copying, not for uploading."""
    import csv
    import io
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["time", "question", "answer_1", "answer_2", "answer_3", "answer_4", "correct_answer_number", "explanation", "source"])
    for quiz in placed:
        answers = list(quiz["a"]) + [""] * (4 - len(quiz["a"]))
        writer.writerow([stamp(quiz["t"]), quiz["q"], *answers, quiz["correct"] + 1, quiz["why"], quiz["src"]])
    return out.getvalue()
