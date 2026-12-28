"""Companion Markdown article generator with structured YAML frontmatter and override preservation."""
from __future__ import annotations

import re
from typing import Any

import yaml

from tubeforge.website.models import EpisodeSourceBundle, LabConfig, QuizDefinition

MANUAL_START = "<!-- prototech:manual-start -->"
MANUAL_END = "<!-- prototech:manual-end -->"


def parse_frontmatter(markdown: str) -> tuple[dict[str, Any], str]:
    """Split YAML frontmatter from a Markdown document."""
    if not markdown.startswith("---\n"):
        return {}, markdown
    end = markdown.find("\n---\n", 4)
    if end == -1:
        return {}, markdown
    raw_yaml = markdown[4:end]
    body = markdown[end + 5 :]
    loaded = yaml.safe_load(raw_yaml)
    return (loaded if isinstance(loaded, dict) else {}), body


def render_frontmatter(metadata: dict[str, Any]) -> str:
    dumped = yaml.safe_dump(metadata, sort_keys=False, allow_unicode=True, width=100).strip()
    return f"---\n{dumped}\n---\n\n"


def build_article_frontmatter(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
    *,
    contract_status: str,
    existing_frontmatter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build structured article metadata associating video, GitHub repo, course, labs, and quizzes."""
    youtube_pending = not bool(source.youtube_video_id)
    metadata: dict[str, Any] = {
        "id": source.slug,
        "slug": source.slug,
        "title": source.title,
        "description": source.summary,
        "language": source.language,
        "status": "ready" if not youtube_pending else "draft",
        "published_at": None,
        "episode_id": source.episode_id,
        "episode_number": source.episode_number,
        "course_id": source.series_id,
        "module_id": source.module_id,
        "difficulty": source.difficulty,
        "prerequisites": list(source.prerequisites),
        "youtube": {
            "video_id": source.youtube_video_id,
            "url": source.youtube_url,
            "playlist_url": source.youtube_playlist_url,
            "pending": youtube_pending,
        },
        "github": {
            "repo_url": source.github_repo_url,
            "code_path": source.github_code_path,
            "notes_url": source.github_notes_url,
            "lab_url": source.github_lab_url,
        },
        "labs": [
            {
                "lab_id": lab.lab_id,
                "component_id": lab.component_id,
                "supported": lab.supported_by_website,
                "github_lab_url": lab.github_lab_url,
            }
            for lab in labs
        ],
        "quiz_id": quiz.quiz_id if quiz else None,
        "related_articles": {
            "previous": list(source.related_previous),
            "next": list(source.related_next),
            "related": list(source.related_articles),
        },
        "sources": [src.to_dict() for src in source.sources],
        "tags": list(source.tags[:12]),
        "contract_status": contract_status,
        "generated_by": "tubeforge.website",
        "editorial_overrides": [],
    }

    if existing_frontmatter:
        overrides = list(existing_frontmatter.get("editorial_overrides") or [])
        metadata["editorial_overrides"] = overrides
        for key in overrides:
            if key in existing_frontmatter:
                metadata[key] = existing_frontmatter[key]
        if existing_frontmatter.get("published_at") and not metadata.get("published_at"):
            metadata["published_at"] = existing_frontmatter["published_at"]

    return metadata


def _lab_embed_block(lab: LabConfig) -> str:
    lines = [
        f"<!-- prototech-lab: {lab.lab_id} component={lab.component_id} -->",
        f"### Interactive Lab: {lab.title}",
        "",
        f"**Learning objective:** {lab.learning_objective}",
        "",
        "Try the following:",
    ]
    lines.extend(f"- {step}" for step in lab.instructions)
    if lab.github_lab_url:
        note = (
            "Run or inspect the companion source in GitHub:"
            if lab.supported_by_website
            else "Interactive browser component queued for ProtoTech website integration — run the companion lab locally via GitHub:"
        )
        lines.extend(["", f"{note} [{lab.github_lab_url}]({lab.github_lab_url})"])
    return "\n".join(lines)


def _extract_code_blocks_from_beats(beats: list[dict[str, Any]], limit: int = 3) -> list[tuple[str, str, str]]:
    blocks: list[tuple[str, str, str]] = []
    for beat in beats:
        kind = beat.get("kind")
        params = beat.get("params") or {}
        if kind == "code" and params.get("code"):
            blocks.append(
                (
                    str(params.get("title") or "Example"),
                    str(params.get("lang") or "python"),
                    str(params["code"]),
                )
            )
        elif kind == "langs" and isinstance(params.get("panes"), list):
            for pane in params["panes"]:
                if isinstance(pane, dict) and pane.get("code"):
                    blocks.append(
                        (
                            str(pane.get("file") or pane.get("lang") or "Example"),
                            str(pane.get("lang") or "python"),
                            str(pane["code"]),
                        )
                    )
                    break
        if len(blocks) >= limit:
            break
    return blocks


def _synthesize_independent_body(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
) -> str:
    """Create a structured, independent technical companion article from verified episode artifacts.

    Never dumps raw spoken transcripts. Synthesizes conceptual sections from chapters, verified
    sources, code snippets, interactive lab embeds, practice questions, and references.
    """
    sections: list[str] = [f"# {source.title}", ""]
    if source.summary:
        sections.extend([source.summary, ""])

    if source.prerequisites:
        sections.append("## Prerequisites")
        sections.append("")
        sections.extend(f"- {item}" for item in source.prerequisites)
        sections.append("")

    if source.learning_objectives:
        sections.append("## What You Will Learn")
        sections.append("")
        sections.extend(f"- {item}" for item in source.learning_objectives)
        sections.append("")

    placed_labs: set[str] = set()
    if source.chapters:
        sections.append("## Core Concepts")
        sections.append("")
        by_chapter: dict[str, list[dict[str, Any]]] = {}
        for beat in source.beats:
            by_chapter.setdefault(str(beat.get("chapter") or ""), []).append(beat)

        for chap in source.chapters:
            sections.append(f"### {chap.title}")
            sections.append("")
            chap_beats = by_chapter.get(chap.chapter_id, [])
            concept_lines: list[str] = []
            for beat in chap_beats:
                params = beat.get("params") or {}
                heading = str(params.get("h") or params.get("title") or "").strip()
                if heading and heading not in concept_lines:
                    concept_lines.append(heading)
            if concept_lines:
                sections.append("Key engineering ideas covered in this section:")
                sections.append("")
                sections.extend(f"- {line}" for line in concept_lines[:6])
                sections.append("")
            else:
                sections.append(
                    f"This section examines **{chap.title}** from first principles, focusing on system mechanics, "
                    "measurable trade-offs, and production failure modes."
                )
                sections.append("")

            for lab in labs:
                if lab.lab_id not in placed_labs and (
                    lab.placement_after_section.lower() in chap.title.lower()
                    or chap.title.lower() in lab.placement_after_section.lower()
                ):
                    sections.extend([_lab_embed_block(lab), ""])
                    placed_labs.add(lab.lab_id)

    code_blocks = _extract_code_blocks_from_beats(source.beats)
    if code_blocks:
        sections.append("## Verified Code Examples")
        sections.append("")
        for title, lang, code in code_blocks:
            sections.append(f"### {title}")
            sections.append("")
            sections.append(f"```{lang}")
            sections.append(code.rstrip())
            sections.append("```")
            sections.append("")

    remaining_labs = [lab for lab in labs if lab.lab_id not in placed_labs]
    if remaining_labs:
        sections.append("## Interactive Labs")
        sections.append("")
        for lab in remaining_labs:
            sections.extend([_lab_embed_block(lab), ""])

    if quiz and quiz.questions:
        sections.append("## Practice Questions")
        sections.append("")
        for idx, q in enumerate(quiz.questions, start=1):
            sections.append(f"{idx}. **{q.prompt}**")
            for opt_idx, opt in enumerate(q.options):
                letter = chr(ord("A") + opt_idx)
                sections.append(f"   - {letter}. {opt}")
            sections.append("")
            if q.explanation:
                correct_labels = ", ".join(chr(ord("A") + i) for i in q.correct_indices if 0 <= i < len(q.options))
                sections.append(f"   **Answer ({correct_labels}):** {q.explanation}")
                sections.append("")

    if source.sources:
        sections.append("## References and Original Sources")
        sections.append("")
        for src in source.sources:
            note = f" — {src.note}" if src.note else ""
            sections.append(f"- [{src.title}]({src.url}){note}")
        sections.append("")

    if source.github_repo_url:
        sections.append("## Companion Repository & Exercises")
        sections.append("")
        target = (
            f"{source.github_repo_url.rstrip('/')}/tree/main/{source.github_code_path.strip('/')}"
            if source.github_code_path
            else source.github_repo_url
        )
        sections.append(f"- Source code, runnable benchmarks, and exercises: [{target}]({target})")
        sections.append("")

    return "\n".join(sections).rstrip() + "\n"


def _extract_manual_blocks(body: str) -> list[str]:
    pattern = re.compile(re.escape(MANUAL_START) + r".*?" + re.escape(MANUAL_END), re.DOTALL)
    return pattern.findall(body)


def build_article_markdown(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
    *,
    contract_status: str,
    existing_markdown: str | None = None,
) -> tuple[dict[str, Any], str]:
    """Build full companion article Markdown, preserving manual edits and editorial overrides."""
    existing_fm: dict[str, Any] | None = None
    existing_body = ""
    if existing_markdown:
        existing_fm, existing_body = parse_frontmatter(existing_markdown)

    frontmatter = build_article_frontmatter(
        source,
        labs,
        quiz,
        contract_status=contract_status,
        existing_frontmatter=existing_fm,
    )

    overrides = set(frontmatter.get("editorial_overrides") or [])
    if existing_body.strip() and "body" in overrides:
        body = existing_body.lstrip("\n")
    elif source.article_override_md:
        override_fm, override_body = parse_frontmatter(source.article_override_md)
        if override_fm:
            for key, value in override_fm.items():
                if key not in {"youtube", "contract_status", "generated_by"} and value not in (None, "", []):
                    frontmatter[key] = value
        body = override_body.lstrip("\n") if override_fm else source.article_override_md.lstrip("\n")
        # Ensure every lab directive is present in authored articles too.
        for lab in labs:
            marker = f"<!-- prototech-lab: {lab.lab_id}"
            if marker not in body:
                body = body.rstrip() + "\n\n" + _lab_embed_block(lab) + "\n"
    else:
        body = _synthesize_independent_body(source, labs, quiz)
        if existing_body:
            preserved = _extract_manual_blocks(existing_body)
            if preserved:
                body = body.rstrip() + "\n\n" + "\n\n".join(preserved) + "\n"

    full_markdown = render_frontmatter(frontmatter) + body.rstrip() + "\n"
    return frontmatter, full_markdown
