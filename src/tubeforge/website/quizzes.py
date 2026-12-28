"""Website quiz converter that reuses existing TubeForge / GitHub quizzes without modifying them."""
from __future__ import annotations

from typing import Any

from tubeforge.website.contract import WebsiteContract
from tubeforge.website.models import EpisodeSourceBundle, QuizDefinition, QuizQuestion


def _normalize_question(
    raw: dict[str, Any],
    *,
    slug: str,
    index: int,
    allowed_types: tuple[str, ...],
) -> QuizQuestion:
    q_type = str(raw.get("type") or "single_choice").strip().lower()
    if q_type not in allowed_types:
        q_type = allowed_types[0] if allowed_types else "single_choice"

    prompt = str(raw.get("prompt") or raw.get("question") or "").strip()
    options = [str(opt).strip() for opt in raw.get("options", []) if str(opt).strip()]

    correct_indices: list[int] = []
    if isinstance(raw.get("correct_indices"), list):
        correct_indices = [int(i) for i in raw["correct_indices"]]
    elif raw.get("answer_index") is not None:
        correct_indices = [int(raw["answer_index"])]
    elif raw.get("correct") is not None:
        correct_indices = [int(raw["correct"])]

    explanation = str(raw.get("explanation") or "").strip()
    concept_tag = str(raw.get("concept_tag") or raw.get("topic") or "").strip()
    qid = str(raw.get("id") or f"{slug}-q{index:02d}").strip()
    return QuizQuestion(
        question_id=qid,
        question_type=q_type,
        prompt=prompt,
        options=options,
        correct_indices=correct_indices,
        explanation=explanation,
        concept_tag=concept_tag,
    )


def build_quiz(source: EpisodeSourceBundle, contract: WebsiteContract) -> QuizDefinition | None:
    """Convert existing episode quizzes into the validated ProtoTech website quiz schema."""
    raw = source.quizzes_raw
    if not isinstance(raw, dict):
        return None
    raw_items = raw.get("quizzes") or raw.get("questions") or []
    if not isinstance(raw_items, list) or not raw_items:
        return None

    questions = [
        _normalize_question(item, slug=source.slug, index=idx, allowed_types=contract.allowed_question_types)
        for idx, item in enumerate(raw_items, start=1)
        if isinstance(item, dict)
    ]
    if not questions:
        return None

    external_exercises: list[dict[str, str]] = []
    website_cfg = source.spec.get("website", {})
    if isinstance(website_cfg.get("external_exercises"), list):
        for ex in website_cfg["external_exercises"]:
            if isinstance(ex, dict) and ex.get("title") and ex.get("url"):
                external_exercises.append(
                    {
                        "title": str(ex["title"]).strip(),
                        "url": str(ex["url"]).strip(),
                        "kind": str(ex.get("kind") or "github_exercise").strip(),
                    }
                )
    elif source.github_repo_url and source.github_code_path:
        base = f"{source.github_repo_url.rstrip('/')}/tree/main/{source.github_code_path.strip('/')}"
        external_exercises.append(
            {
                "title": f"Companion GitHub labs & exercises ({source.github_code_path.strip('/')})",
                "url": base,
                "kind": "github_repository",
            }
        )

    quiz_title = str(raw.get("title") or f"{source.title} — Practice Quiz").strip()
    quiz_id = str(website_cfg.get("quiz_id") or f"{source.slug}-quiz").strip()
    return QuizDefinition(
        quiz_id=quiz_id,
        episode_id=source.episode_id,
        article_slug=source.slug,
        title=quiz_title,
        language=source.language,
        questions=questions,
        passing_score=int(website_cfg.get("quiz_passing_score") or 70),
        external_exercises=external_exercises,
        github_quiz_url=source.github_quiz_url or "",
        contract_status=contract.status,
    )
