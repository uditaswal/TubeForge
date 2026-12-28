"""Companion Markdown article generator conforming strictly to ``prototech-content`` rules.

- Frontmatter conforms to ``schemas/article.schema.json`` (``additionalProperties: false``).
- Body uses Markdown + math + fenced code + ``::lab{id="..."}`` / ``::quiz{id="..."}`` directives,
  with zero raw HTML (not even HTML comments) so it passes ``prototech-content/tools/validate.mjs``.
- Editorial overrides and manual sections are persisted in the local bundle sidecar
  ``editorial-overrides.json`` and re-applied idempotently on re-export without duplication.
"""
from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import yaml

from tubeforge.website.models import EpisodeSourceBundle, LabConfig, QuizDefinition

_RAW_HTML_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)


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


def _normalize_tags(tags: list[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for tag in tags:
        clean = str(tag).strip()[:200]
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
    return out[:10] or ["engineering"]


def build_article_frontmatter(
    source: EpisodeSourceBundle,
    *,
    existing_frontmatter: dict[str, Any] | None = None,
    editorial_overrides: dict[str, Any] | None = None,
    authored_frontmatter: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build ``schemas/article.schema.json`` compliant frontmatter with deterministic override priority.

    Precedence (lowest -> highest):
    1. Generated defaults from ``spec.json`` / episode metadata
    2. Authored frontmatter from ``config/longform-tech/<slug>/article.md`` (non-upload fields)
    3. Preserved upload metadata (``videoId``, ``publishAt``, ``status``) from existing bundle
    4. Explicit operator ``editorial_overrides["override_fields"]`` (always wins)
    """
    existing = existing_frontmatter or {}
    authored = authored_frontmatter or {}
    overrides_cfg = editorial_overrides or {}
    override_fields: dict[str, Any] = (
        dict(overrides_cfg.get("override_fields") or {})
        if isinstance(overrides_cfg.get("override_fields"), dict)
        else {}
    )

    publish_at = (
        source.publish_at
        or str(existing.get("publishAt") or "").strip()
        or str(authored.get("publishAt") or "").strip()
        or datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    )

    video_id = source.youtube_video_id or (str(existing.get("videoId") or "").strip() or None)
    status = str(existing.get("status") or "draft").strip()
    if status not in {"draft", "published"}:
        status = "draft"

    metadata: dict[str, Any] = {
        "schema": 1,
        "id": source.slug,
        "slug": source.slug,
        "title": source.title,
        "description": source.summary or source.title,
        "status": status,
        "publishAt": publish_at,
        "category": source.category,
        "tags": _normalize_tags(source.tags),
        "course": {"id": source.series_id, "episode": source.episode_number},
    }

    if source.github_links:
        metadata["github"] = [dict(item) for item in source.github_links]
    if source.related_articles:
        metadata["related"] = list(source.related_articles)
    if source.thumbnail_ref and not source.thumbnail_ref.startswith(("http://", "https://", "/")):
        # Only set cover when explicitly configured via spec.website.cover
        if str(source.spec.get("website", {}).get("cover") or "").strip():
            metadata["cover"] = str(source.spec["website"]["cover"]).strip()
    if video_id:
        metadata["videoId"] = video_id

    # Apply authored frontmatter (only allowed schema fields, never overwriting live upload videoId)
    allowed_authored = {"title", "description", "category", "tags", "github", "related", "cover", "updatedAt"}
    for key in allowed_authored:
        if key in authored and authored[key] not in (None, "", []):
            metadata[key] = authored[key]

    # Preserve updatedAt if previously set
    if existing.get("updatedAt") and "updatedAt" not in metadata:
        metadata["updatedAt"] = existing["updatedAt"]

    # Operator editorial overrides ALWAYS win
    allowed_schema_keys = {
        "title", "description", "status", "publishAt", "updatedAt",
        "category", "tags", "videoId", "course", "github", "related", "cover",
    }
    for key, val in override_fields.items():
        if key in allowed_schema_keys and val is not None:
            metadata[key] = val

    return metadata


def _lab_directive_block(lab: LabConfig) -> str:
    return f'::lab{{id="{lab.lab_id}"}}'


def _quiz_directive_block(quiz: QuizDefinition) -> str:
    return f'::quiz{{id="{quiz.quiz_id}"}}'


def _extract_code_blocks_from_beats(beats: list[dict[str, Any]], limit: int = 4) -> list[tuple[str, str, str]]:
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


def _summarize_beat_points(chap_beats: list[dict[str, Any]]) -> list[str]:
    """Extract real concept points and verified numbers from parsed production beats."""
    points: list[str] = []
    seen: set[str] = set()
    for beat in chap_beats:
        params = beat.get("params") or {}
        heading = str(params.get("h") or params.get("title") or "").strip()
        text = " ".join(str(beat.get("text") or "").split())
        if heading and heading.lower() not in seen:
            seen.add(heading.lower())
            snippet = text[:220].rsplit(" ", 1)[0] + ("..." if len(text) > 220 else "") if text else ""
            line = f"**{heading}:** {snippet}" if snippet else f"**{heading}**"
            points.append(line)
        elif text and len(points) < 3:
            snippet = text[:220].rsplit(" ", 1)[0] + ("..." if len(text) > 220 else "")
            if snippet.lower() not in seen:
                seen.add(snippet.lower())
                points.append(snippet)
    return points[:6]


def _synthesize_independent_body(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
) -> str:
    """Synthesize a structured draft body grounded in parsed beats, proofs, labs, and sources."""
    sections: list[str] = []
    if source.summary:
        sections.extend([source.summary, ""])

    if source.prerequisites:
        sections.extend(["## Prerequisites", ""])
        sections.extend(f"- {item}" for item in source.prerequisites)
        sections.append("")

    if source.learning_objectives:
        sections.extend(["## What You Will Learn", ""])
        sections.extend(f"- {item}" for item in source.learning_objectives)
        sections.append("")

    placed_labs: set[str] = set()
    if source.chapters:
        by_chapter: dict[str, list[dict[str, Any]]] = {}
        for beat in source.beats:
            by_chapter.setdefault(str(beat.get("chapter") or ""), []).append(beat)

        for chap in source.chapters:
            sections.extend([f"## {chap.title}", ""])
            chap_beats = by_chapter.get(chap.chapter_id, [])
            points = _summarize_beat_points(chap_beats)
            if points:
                sections.extend(f"- {pt}" for pt in points)
                sections.append("")

            for lab in labs:
                if lab.lab_id not in placed_labs and (
                    lab.placement_after_section.lower() in chap.title.lower()
                    or chap.title.lower() in lab.placement_after_section.lower()
                ):
                    sections.extend([_lab_directive_block(lab), ""])
                    placed_labs.add(lab.lab_id)

    code_blocks = _extract_code_blocks_from_beats(source.beats)
    if code_blocks:
        sections.extend(["## Verified Code Examples", ""])
        for title, lang, code in code_blocks:
            sections.extend([f"### {title}", "", f"```{lang}", code.rstrip(), "```", ""])

    remaining_labs = [lab for lab in labs if lab.lab_id not in placed_labs]
    if remaining_labs:
        sections.extend(["## Interactive Labs", ""])
        for lab in remaining_labs:
            sections.extend([f"### {lab.title}", "", lab.description, "", _lab_directive_block(lab), ""])

    if quiz and quiz.questions:
        sections.extend(["## Practice Quiz", "", _quiz_directive_block(quiz), ""])

    if source.sources:
        sections.extend(["## References and Original Sources", ""])
        for src in source.sources:
            note = f" — {src.note}" if src.note else ""
            sections.append(f"- [{src.title}]({src.url}){note}")
        sections.append("")

    if source.github_links:
        sections.extend(["## Companion Repository", ""])
        for link in source.github_links:
            sections.append(f"- [{link['label']}]({link['url']})")
        sections.append("")

    return "\n".join(sections).rstrip() + "\n"


def _strip_html_comments(body: str) -> str:
    """Remove HTML comments outside fenced code blocks so exported Markdown has zero raw HTML."""
    out: list[str] = []
    in_fence = False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            in_fence = not in_fence
            out.append(line)
            continue
        if in_fence:
            out.append(line)
        else:
            cleaned = _RAW_HTML_COMMENT_RE.sub("", line)
            if cleaned or not line.strip():
                out.append(cleaned)
    return "\n".join(out)


def _apply_manual_sections(body: str, manual_sections: list[dict[str, str]]) -> str:
    """Append operator manual sections cleanly without duplicating them across re-exports."""
    result = body.rstrip()
    for sec in manual_sections:
        heading = str(sec.get("heading") or "").strip()
        content = str(sec.get("markdown") or "").strip()
        if not content:
            continue
        heading_line = f"## {heading}" if heading and not heading.startswith("#") else heading
        if heading_line and heading_line in result:
            continue
        if content in result:
            continue
        block = f"{heading_line}\n\n{content}" if heading_line else content
        result = result + "\n\n" + block
    return result + "\n"


def build_article_markdown(
    source: EpisodeSourceBundle,
    labs: list[LabConfig],
    quiz: QuizDefinition | None,
    *,
    existing_markdown: str | None = None,
    editorial_overrides: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str, bool]:
    """Build schema-valid companion article Markdown, preserving manual overrides and sections.

    Returns ``(frontmatter, full_markdown, is_authored_article)``.
    """
    existing_fm: dict[str, Any] | None = None
    existing_body = ""
    if existing_markdown:
        existing_fm, existing_body = parse_frontmatter(existing_markdown)

    authored_fm: dict[str, Any] | None = None
    authored_body = ""
    is_authored = False
    if source.article_override_md:
        authored_fm, authored_body = parse_frontmatter(source.article_override_md)
        if not authored_fm:
            authored_body = source.article_override_md
        is_authored = True

    overrides = editorial_overrides or {}
    frontmatter = build_article_frontmatter(
        source,
        existing_frontmatter=existing_fm,
        editorial_overrides=overrides,
        authored_frontmatter=authored_fm,
    )

    if overrides.get("preserve_body") and existing_body.strip():
        body = existing_body.lstrip("\n")
        is_authored = True
    elif is_authored:
        body = authored_body.lstrip("\n")
        # Ensure all lab & quiz directives are present cleanly without raw HTML comments
        for lab in labs:
            directive = _lab_directive_block(lab)
            if directive not in body:
                body = body.rstrip() + "\n\n" + directive + "\n"
        if quiz:
            q_directive = _quiz_directive_block(quiz)
            if q_directive not in body:
                body = body.rstrip() + "\n\n" + q_directive + "\n"
    else:
        body = _synthesize_independent_body(source, labs, quiz)

    manual_sections = overrides.get("manual_sections")
    if isinstance(manual_sections, list) and manual_sections:
        body = _apply_manual_sections(body, [s for s in manual_sections if isinstance(s, dict)])

    body = _strip_html_comments(body).strip() + "\n"
    full_markdown = render_frontmatter(frontmatter) + body
    return frontmatter, full_markdown, is_authored
