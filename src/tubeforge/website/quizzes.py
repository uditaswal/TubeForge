"""Website quiz converter conforming strictly to ``prototech-content/schemas/quiz.schema.json``."""
from __future__ import annotations

import re
from typing import Any

from tubeforge.website.contract import WebsiteContract
from tubeforge.website.models import EpisodeSourceBundle, QuizDefinition, QuizQuestion


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "item"


def _normalize_question(raw: dict[str, Any], *, slug: str, index: int) -> QuizQuestion:
    prompt = str(raw.get("prompt") or raw.get("question") or "").strip()
    options = [str(opt).strip() for opt in raw.get("options", []) if str(opt).strip()]

    answer = -1
    if raw.get("answer") is not None:
        answer = int(raw["answer"])
    elif raw.get("answer_index") is not None:
        answer = int(raw["answer_index"])
    elif isinstance(raw.get("correct_indices"), list) and raw["correct_indices"]:
        answer = int(raw["correct_indices"][0])
    elif raw.get("correct") is not None:
        answer = int(raw["correct"])

    explanation = str(raw.get("explanation") or "").strip()
    qid = _slugify(str(raw.get("id") or f"{slug}-q{index:02d}"))
    return QuizQuestion(
        question_id=qid,
        prompt=prompt,
        options=options,
        answer=answer,
        explanation=explanation,
    )


def build_quiz(source: EpisodeSourceBundle, contract: WebsiteContract) -> QuizDefinition | None:
    """Convert existing episode quizzes into ``prototech-content/schemas/quiz.schema.json`` format."""
    _ = contract
    raw = source.quizzes_raw
    if not isinstance(raw, dict):
        return None
    raw_items = raw.get("quizzes") or raw.get("questions") or []
    if not isinstance(raw_items, list) or not raw_items:
        return None

    questions = [
        _normalize_question(item, slug=source.slug, index=idx)
        for idx, item in enumerate(raw_items, start=1)
        if isinstance(item, dict)
    ]
    if not questions:
        return None

    website_cfg = source.spec.get("website", {})
    quiz_title = str(raw.get("title") or f"{source.title} — Practice Quiz").strip()
    quiz_id = _slugify(str(website_cfg.get("quiz_id") or f"{source.slug}-quiz"))
    return QuizDefinition(
        quiz_id=quiz_id,
        title=quiz_title,
        questions=questions,
    )
