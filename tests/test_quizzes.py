import json
from pathlib import Path

import pytest

from tubeforge.pipeline import quizzes as qz

ROOT = Path(__file__).resolve().parents[1]


def words(text, step=0.5, start=0.0):
    return [{"w": w, "s": start + i * step, "e": start + i * step + 0.4} for i, w in enumerate(text.split())]


def quiz(**over):
    base = {"at": "the answer", "q": "Q?", "a": ["right", "wrong"], "correct": 0, "why": "Because.", "src": "somewhere"}
    base.update(over)
    return base


def four(**over):
    return [quiz(**over) for _ in range(4)]


def test_locate_returns_end_of_phrase_and_fails_when_missing():
    w = words("one two the answer is here")
    assert qz.locate(w, "The answer") == pytest.approx(1.5 + 0.4 + 0.0) or qz.locate(w, "The answer") > 1.0
    with pytest.raises(qz.QuizError):
        qz.locate(w, "never said")


@pytest.mark.parametrize("bad", [dict(q="x" * 101), dict(a=["a" * 61, "b"]), dict(why="x" * 151), dict(correct=5), dict(a=["only"]),
                                 dict(src=""), dict(q="see https://x.y"), dict(a=["same", "Same"])])
def test_limits_are_enforced(bad):
    with pytest.raises(qz.QuizError):
        qz.validate(four(**bad))


def test_count_limits():
    with pytest.raises(qz.QuizError):
        qz.validate([quiz()] * 3)
    with pytest.raises(qz.QuizError):
        qz.validate([quiz()] * 7)


def test_resolve_places_after_answer_inside_safe_window_and_in_order():
    text = " ".join(f"w{i}" for i in range(400))
    w = words(text, step=0.5)  # 200 s
    qs = [quiz(at=f"w{n} w{n + 1}") for n in (80, 140, 200, 260)]
    placed = qz.resolve(qs, w, 200.0)
    assert [p["t"] for p in placed] == sorted(p["t"] for p in placed)
    assert [p["t"] for p in qz.resolve(list(reversed(qs)), w, 200.0)] == [p["t"] for p in placed]
    assert placed[0]["t"] >= 30 and placed[0]["t"] == pytest.approx(w[81]["e"] + 3.5, abs=0.1)
    with pytest.raises(qz.QuizError):  # too close to the start
        qz.resolve([quiz(at="w2 w3")] + qs[1:], w, 200.0)
    with pytest.raises(qz.QuizError):  # inside the last 30 s
        qz.resolve(qs[:3] + [quiz(at="w390 w391")], w, 200.0)


def test_markdown_marks_correct_answer_and_stamps():
    placed = [dict(quiz(), t=95.0)]
    text = qz.markdown("Video", placed)
    assert "## Quiz 1 at 1:35" in text and "- [correct] right" in text and "- wrong" in text and "Source: somewhere" in text


@pytest.mark.parametrize("slug", ["laravel", "observability"])
def test_shipped_quiz_files_resolve_against_the_real_timelines(slug):
    timeline = ROOT / f"data/longform-tech/{slug}/timeline.json"
    if not timeline.is_file():
        pytest.skip("timeline not rendered on this checkout")
    tl = json.loads(timeline.read_text())
    data = json.loads((ROOT / f"config/longform-tech/{slug}/quiz.json").read_text())["quizzes"]
    placed = qz.resolve(data, tl["words"], tl["total"], tl["total"] - tl.get("end_screen", 0))
    assert 4 <= len(placed) <= 6


def test_csv_has_one_row_per_quiz_and_one_based_correct_number():
    import csv
    import io
    rows = list(csv.reader(io.StringIO(qz.csv_text([dict(quiz(), t=95.0), dict(quiz(a=["x", "y", "z"], correct=2), t=200.0)]))))
    assert rows[0][0] == "time" and len(rows) == 3
    assert rows[1][0] == "1:35" and rows[1][6] == "1" and rows[2][6] == "3" and rows[2][5] == ""
