"""Reusable ProtoTech website content exporter and local bundle lifecycle manager."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tubeforge.website.article import build_article_markdown
from tubeforge.website.contract import WebsiteContract, load_contract
from tubeforge.website.courses import (
    KNOWN_SERIES,
    build_course_episode_entry,
    build_initial_course_manifest,
    merge_course_manifest,
)
from tubeforge.website.labs import build_labs
from tubeforge.website.models import ChapterRef, ContentBundle, EpisodeSourceBundle, SourceRef
from tubeforge.website.quizzes import build_quiz
from tubeforge.website.validator import ValidationReport, validate_bundle


_URL_EXTRACT_RE = re.compile(r"https?://[^\s)>]+")
_CHAPTER_LINE_RE = re.compile(r"^(?:(\d+:\d+(?::\d+)?)\s+)?(.+)$")


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _infer_series_and_episode(slug: str, spec: dict[str, Any]) -> tuple[str, str, int | None, str, str]:
    website_cfg = spec.get("website", {}) if isinstance(spec.get("website"), dict) else {}
    lower = slug.lower()

    if website_cfg.get("course_id"):
        cid = str(website_cfg["course_id"]).strip()
    elif lower.startswith("sd-ep") or "system-design" in lower:
        cid = "system-design-ai-era"
    elif lower.startswith("dsa-day") or "dsa" in lower:
        cid = "dsa-ai-era"
    elif "ai-" in lower or "llm" in lower or "rag" in lower:
        cid = "ai-engineering"
    else:
        cid = "prototech-deep-dives"

    ep_num: int | None = website_cfg.get("episode_number")
    if ep_num is None:
        m = re.search(r"(?:ep|day)0*(\d+)", lower)
        if m:
            ep_num = int(m.group(1))
    else:
        ep_num = int(ep_num)

    defaults = KNOWN_SERIES.get(cid)
    series_title = str(website_cfg.get("course_title") or (defaults.title if defaults else "ProtoTech Engineering Deep Dives"))
    module_id = str(website_cfg.get("module_id") or (defaults.default_module_id if defaults else "module-01-core"))
    module_title = str(website_cfg.get("module_title") or (defaults.default_module_title if defaults else "Core Deep Dives"))
    return cid, series_title, ep_num, module_id, module_title


def _parse_research_sources(research_md: str, description_extra: str = "") -> list[SourceRef]:
    seen: set[str] = set()
    sources: list[SourceRef] = []
    for raw in (research_md, description_extra):
        for line in raw.splitlines():
            stripped = line.strip().lstrip("-*• ").strip()
            if not stripped:
                continue
            urls = _URL_EXTRACT_RE.findall(stripped)
            for url in urls:
                clean_url = url.rstrip(".,;)")
                if clean_url in seen:
                    continue
                seen.add(clean_url)
                label = stripped.replace(url, "").strip(" :-—–()[]")
                if not label or label.lower().startswith("http"):
                    label = clean_url.split("//", 1)[-1].split("/", 1)[0]
                sources.append(SourceRef(title=label[:140], url=clean_url))
    return sources


def _parse_script_beats(script_path: Path) -> tuple[str, list[dict[str, Any]], list[ChapterRef]]:
    if not script_path.is_file():
        return "", [], []
    text = script_path.read_text(encoding="utf-8")
    beats: list[dict[str, Any]] = []
    chapters: list[ChapterRef] = []
    current_chapter = "c00"
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [line for line in block.splitlines() if line.strip()]
        if not lines:
            continue
        if lines[0].startswith("## "):
            header = lines[0][3:].strip()
            if "|" in header:
                cid, title = [part.strip() for part in header.split("|", 1)]
            else:
                cid, title = f"c{len(chapters):02d}", header
            current_chapter = cid
            chapters.append(ChapterRef(chapter_id=cid, title=title))
            lines = lines[1:]
        if not lines:
            continue
        if lines[0].startswith("@"):
            parts = lines[0][1:].split(None, 1)
            kind = parts[0]
            params: dict[str, Any] = {}
            if len(parts) > 1:
                try:
                    params = json.loads(parts[1])
                except json.JSONDecodeError:
                    params = {}
            beats.append({"chapter": current_chapter, "kind": kind, "params": params, "text": " ".join(lines[1:])})
    return text, beats, chapters


def _parse_chapters_from_work(work_dir: Path | None, fallback: list[ChapterRef]) -> list[ChapterRef]:
    if not work_dir:
        return fallback
    timeline_path = work_dir / "timeline.json"
    if timeline_path.is_file():
        try:
            tl = json.loads(timeline_path.read_text(encoding="utf-8"))
            chaps = tl.get("chapters") or []
            if chaps:
                out: list[ChapterRef] = []
                for idx, item in enumerate(chaps):
                    t = float(item.get("t") or 0.0)
                    s = int(t) if idx else 0
                    stamp = f"{s // 60}:{s % 60:02d}"
                    out.append(
                        ChapterRef(
                            chapter_id=str(item.get("id") or f"c{idx:02d}"),
                            title=str(item.get("title") or "").strip(),
                            start_seconds=t,
                            timestamp=stamp,
                        )
                    )
                return out
        except (OSError, json.JSONDecodeError):
            pass
    chapters_txt = work_dir / "chapters.txt"
    if chapters_txt.is_file():
        out = []
        for idx, line in enumerate(chapters_txt.read_text(encoding="utf-8").splitlines()):
            line = line.strip()
            if not line:
                continue
            m = _CHAPTER_LINE_RE.match(line)
            if m:
                out.append(ChapterRef(chapter_id=f"c{idx:02d}", title=m.group(2).strip(), timestamp=m.group(1) or ""))
        if out:
            return out
    return fallback


def discover_longform_episode(
    config_dir: Path,
    work_dir: Path | None = None,
    *,
    youtube_video_id: str | None = None,
    youtube_playlist_url: str | None = None,
    article_file: Path | None = None,
    base_url: str = "https://prototech.co.in",
) -> EpisodeSourceBundle:
    """Gather all existing artifacts for a TubeForge long-form tech video without mutating them."""
    config_dir = Path(config_dir).resolve()
    spec_path = config_dir / "spec.json"
    if not spec_path.is_file():
        raise FileNotFoundError(f"spec.json not found in {config_dir}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    slug = str(spec.get("slug") or config_dir.name).strip()
    title = str(spec.get("title") or slug).strip()
    language = str(spec.get("language") or "en-US").strip()
    website_cfg = spec.get("website", {}) if isinstance(spec.get("website"), dict) else {}
    yt_cfg = spec.get("youtube", {}) if isinstance(spec.get("youtube"), dict) else {}

    series_id, series_title, ep_num, module_id, module_title = _infer_series_and_episode(slug, spec)
    episode_id = str(website_cfg.get("episode_id") or f"{series_id}:{slug}").strip()

    script_rel = str(spec.get("script") or "script.lf")
    script_text, beats, script_chapters = _parse_script_beats(config_dir / script_rel)
    chapters = _parse_chapters_from_work(work_dir, script_chapters)

    research_path = config_dir / "research.md"
    research_md = research_path.read_text(encoding="utf-8") if research_path.is_file() else ""
    sources = _parse_research_sources(research_md, str(spec.get("description_extra") or ""))

    proofs_path = config_dir / "proofs.py"
    proofs_py = proofs_path.read_text(encoding="utf-8") if proofs_path.is_file() else ""

    description_txt = ""
    if work_dir and (work_dir / "description.txt").is_file():
        description_txt = (work_dir / "description.txt").read_text(encoding="utf-8")

    quizzes_raw: dict[str, Any] | None = None
    for qname in ("quizzes.json", "quiz.json"):
        qpath = config_dir / qname
        if qpath.is_file():
            quizzes_raw = json.loads(qpath.read_text(encoding="utf-8"))
            break

    article_override_md: str | None = None
    chosen_article = article_file or (config_dir / "article.md" if (config_dir / "article.md").is_file() else None)
    if chosen_article and Path(chosen_article).is_file():
        article_override_md = Path(chosen_article).read_text(encoding="utf-8")

    series_defaults = KNOWN_SERIES.get(series_id)
    github_repo_url = str(
        website_cfg.get("github_repo_url")
        or (series_defaults.github_repo_url if series_defaults else "")
    ).strip() or None
    github_code_path = str(website_cfg.get("github_code_path") or "").strip() or None
    if not github_code_path and ep_num is not None:
        if series_id == "system-design-ai-era":
            github_code_path = f"ep-{ep_num:02d}"
        elif series_id == "dsa-ai-era":
            github_code_path = f"day-{ep_num:02d}"

    github_notes_url = str(website_cfg.get("github_notes_url") or "").strip() or (
        f"{github_repo_url.rstrip('/')}/tree/main/{github_code_path}" if github_repo_url and github_code_path else None
    )
    github_lab_url = str(website_cfg.get("github_lab_url") or "").strip() or github_notes_url
    github_quiz_url = str(website_cfg.get("github_quiz_url") or "").strip() or (
        f"{github_repo_url.rstrip('/')}/blob/main/{github_code_path}/quiz.py" if github_repo_url and github_code_path else None
    )

    vid = (youtube_video_id or str(website_cfg.get("youtube_video_id") or "").strip()) or None
    yt_url = f"https://www.youtube.com/watch?v={vid}" if vid else None
    playlist = (youtube_playlist_url or str(website_cfg.get("youtube_playlist_url") or "").strip()) or None

    prerequisites = list(
        website_cfg.get("prerequisites")
        or (list(series_defaults.prerequisites) if series_defaults else [])
    )
    difficulty = str(
        website_cfg.get("difficulty") or (series_defaults.difficulty if series_defaults else "intermediate")
    )

    return EpisodeSourceBundle(
        slug=slug,
        episode_id=episode_id,
        title=title,
        language=language,
        series_id=series_id,
        series_title=series_title,
        episode_number=ep_num,
        module_id=module_id,
        module_title=module_title,
        config_dir=config_dir,
        work_dir=work_dir.resolve() if work_dir else None,
        spec=spec,
        script_text=script_text,
        beats=beats,
        research_md=research_md,
        sources=sources,
        chapters=chapters,
        proofs_py=proofs_py,
        description_txt=description_txt,
        article_override_md=article_override_md,
        youtube_video_id=vid,
        youtube_url=yt_url,
        youtube_playlist_url=playlist,
        github_repo_url=github_repo_url,
        github_code_path=github_code_path,
        github_notes_url=github_notes_url,
        github_lab_url=github_lab_url,
        github_quiz_url=github_quiz_url,
        thumbnail_ref=str(website_cfg.get("thumbnail_ref") or f"assets/thumbnails/{slug}.png"),
        quizzes_raw=quizzes_raw,
        difficulty=difficulty,
        prerequisites=prerequisites,
        related_previous=list(website_cfg.get("related_previous") or []),
        related_next=list(website_cfg.get("related_next") or []),
        related_articles=list(website_cfg.get("related_articles") or []),
        tags=[str(t) for t in yt_cfg.get("tags", []) if str(t).strip()],
        summary=str(yt_cfg.get("summary") or "").strip(),
        learning_objectives=[str(x) for x in yt_cfg.get("learn", []) if str(x).strip()],
        base_url=base_url,
    )


@dataclass
class ExportResult:
    bundle_dir: Path
    bundle: ContentBundle
    validation: ValidationReport
    publish_state: dict[str, Any]
    written_files: list[str]


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def export_bundle(
    source: EpisodeSourceBundle,
    export_root: Path,
    *,
    contract: WebsiteContract | None = None,
    repo_path: Path | str | None = None,
    require_youtube_id: bool = False,
) -> ExportResult:
    """Generate, validate, and persist a complete local ProtoTech website content bundle."""
    loaded_contract = contract or load_contract(repo_path)
    export_root = Path(export_root).resolve()
    bundle_dir = export_root / source.slug
    bundle_dir.mkdir(parents=True, exist_ok=True)

    labs, component_requests = build_labs(source, loaded_contract)
    quiz = build_quiz(source, loaded_contract)

    existing_article_path = bundle_dir / "article.md"
    existing_markdown = existing_article_path.read_text(encoding="utf-8") if existing_article_path.is_file() else None
    frontmatter, article_markdown = build_article_markdown(
        source,
        labs,
        quiz,
        contract_status=loaded_contract.status,
        existing_markdown=existing_markdown,
    )

    episode_entry = build_course_episode_entry(source, labs, quiz)
    incoming_course = build_initial_course_manifest(source, episode_entry, contract_status=loaded_contract.status)

    existing_course: dict[str, Any] | None = None
    course_file_candidates = [export_root / "_courses" / f"{source.series_id}.json"]
    if loaded_contract.repo_path:
        course_file_candidates.insert(0, loaded_contract.repo_path / loaded_contract.paths.courses_dir / f"{source.series_id}.json")
    for cand in course_file_candidates:
        if cand.is_file():
            existing_course = json.loads(cand.read_text(encoding="utf-8"))
            break

    merged_course = merge_course_manifest(
        existing_course,
        incoming_course,
        module_id=source.module_id,
        module_title=source.module_title,
        episode_entry=episode_entry,
    )

    bundle = ContentBundle(
        slug=source.slug,
        episode_id=source.episode_id,
        course_id=source.series_id,
        contract_status=loaded_contract.status,
        contract_verified=loaded_contract.verified,
        article_frontmatter=frontmatter,
        article_markdown=article_markdown,
        labs=labs,
        component_requests=component_requests,
        quiz=quiz,
        course_manifest=merged_course,
        course_episode_entry=episode_entry,
        youtube_pending=not bool(source.youtube_video_id),
        editorial_overrides=list(frontmatter.get("editorial_overrides") or []),
        source_paths={
            "config_dir": str(source.config_dir),
            "work_dir": str(source.work_dir) if source.work_dir else "",
        },
    )

    report = validate_bundle(
        bundle,
        loaded_contract,
        require_youtube_id=require_youtube_id,
        existing_export_roots=[export_root],
    )

    written: list[str] = []
    article_path = bundle_dir / "article.md"
    article_path.write_text(article_markdown, encoding="utf-8")
    written.append("article.md")

    labs_dir = bundle_dir / "labs"
    for lab in labs:
        rel = f"labs/{lab.lab_id}.json"
        _write_json(bundle_dir / rel, lab.to_dict())
        written.append(rel)

    for req in component_requests:
        rel = f"component-requests/{req.request_id}.json"
        _write_json(bundle_dir / rel, req.to_dict())
        written.append(rel)

    if quiz:
        rel = f"quizzes/{quiz.quiz_id}.json"
        _write_json(bundle_dir / rel, quiz.to_dict())
        written.append(rel)

    course_rel = f"courses/{source.series_id}.json"
    _write_json(bundle_dir / course_rel, merged_course)
    written.append(course_rel)
    _write_json(export_root / "_courses" / f"{source.series_id}.json", merged_course)

    patch_rel = "course-manifest-patch.json"
    _write_json(
        bundle_dir / patch_rel,
        {
            "course_id": source.series_id,
            "module_id": source.module_id,
            "module_title": source.module_title,
            "episode": episode_entry,
        },
    )
    written.append(patch_rel)

    val_rel = "validation-report.json"
    _write_json(bundle_dir / val_rel, report.to_dict())
    written.append(val_rel)

    bundle_meta = {
        "schema_version": 1,
        "slug": source.slug,
        "episode_id": source.episode_id,
        "title": source.title,
        "course_id": source.series_id,
        "module_id": source.module_id,
        "module_title": source.module_title,
        "article_url": source.article_url,
        "course_url": source.course_url,
        "youtube_video_id": source.youtube_video_id,
        "youtube_url": source.youtube_url,
        "youtube_pending": not bool(source.youtube_video_id),
        "github_repo_url": source.github_repo_url,
        "github_code_path": source.github_code_path,
        "lab_ids": [lab.lab_id for lab in labs],
        "component_request_ids": [req.request_id for req in component_requests],
        "quiz_id": quiz.quiz_id if quiz else None,
        "contract_status": loaded_contract.status,
        "contract_verified": loaded_contract.verified,
        "validation_ok": report.ok,
        "review_queue": report.review_queue,
        "article_sha256": _sha256_text(article_markdown),
        "generated_at": datetime.now(UTC).isoformat(),
        "source_paths": bundle.source_paths,
        "files": sorted(written),
    }
    _write_json(bundle_dir / "bundle.json", bundle_meta)
    written.append("bundle.json")

    state_path = bundle_dir / "publish-state.json"
    prev_state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    if not report.ok:
        lifecycle_status = "review_queue"
    elif not source.youtube_video_id:
        lifecycle_status = "pending_youtube_id"
    elif not loaded_contract.verified:
        lifecycle_status = "draft_contract_unverified"
    else:
        lifecycle_status = "ready_to_publish"

    publish_state = {
        "slug": source.slug,
        "episode_id": source.episode_id,
        "status": lifecycle_status,
        "attempts": int(prev_state.get("attempts") or 0),
        "last_error": prev_state.get("last_error"),
        "last_revision_sha": prev_state.get("last_revision_sha"),
        "published_at": prev_state.get("published_at"),
        "updated_at": datetime.now(UTC).isoformat(),
        "contract_status": loaded_contract.status,
        "validation_ok": report.ok,
        "youtube_pending": not bool(source.youtube_video_id),
    }
    _write_json(state_path, publish_state)
    written.append("publish-state.json")

    return ExportResult(
        bundle_dir=bundle_dir,
        bundle=bundle,
        validation=report,
        publish_state=publish_state,
        written_files=sorted(written),
    )


def attach_youtube_metadata(
    bundle_dir: Path,
    *,
    video_id: str,
    playlist_url: str | None = None,
    repo_path: Path | str | None = None,
) -> ExportResult:
    """Attach a real YouTube video ID to an already-exported local bundle without regenerating the video."""
    bundle_dir = Path(bundle_dir).resolve()
    meta = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    source_paths = meta.get("source_paths") or {}
    config_dir = Path(source_paths["config_dir"])
    work_dir = Path(source_paths["work_dir"]) if source_paths.get("work_dir") else None
    source = discover_longform_episode(
        config_dir,
        work_dir,
        youtube_video_id=video_id,
        youtube_playlist_url=playlist_url,
    )
    return export_bundle(source, bundle_dir.parent, repo_path=repo_path)


def load_bundle_state(bundle_dir: Path) -> dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    meta = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    val = json.loads((bundle_dir / "validation-report.json").read_text(encoding="utf-8"))
    state = json.loads((bundle_dir / "publish-state.json").read_text(encoding="utf-8"))
    return {"bundle": meta, "validation": val, "publish_state": state}


def preview_bundle(bundle_dir: Path) -> dict[str, Any]:
    """Return a concise preview summary of a pending local website bundle."""
    bundle_dir = Path(bundle_dir).resolve()
    data = load_bundle_state(bundle_dir)
    article_text = (bundle_dir / "article.md").read_text(encoding="utf-8")
    headings = [line.strip() for line in article_text.splitlines() if line.startswith("#")]
    return {
        "slug": data["bundle"]["slug"],
        "title": data["bundle"]["title"],
        "article_url": data["bundle"]["article_url"],
        "course_id": data["bundle"]["course_id"],
        "status": data["publish_state"]["status"],
        "validation_ok": data["validation"]["ok"],
        "error_count": data["validation"]["error_count"],
        "warning_count": data["validation"]["warning_count"],
        "word_count": len(article_text.split()),
        "headings": headings,
        "labs": data["bundle"]["lab_ids"],
        "component_requests": data["bundle"]["component_request_ids"],
        "quiz_id": data["bundle"]["quiz_id"],
        "files": data["bundle"]["files"],
    }


def backfill_candidates(config_root: Path, work_root: Path | None = None) -> list[dict[str, Any]]:
    """List eligible long-form tech episodes for explicit backfill (never auto-publishes)."""
    config_root = Path(config_root).resolve()
    candidates: list[dict[str, Any]] = []
    if not config_root.is_dir():
        return candidates
    for spec_path in sorted(config_root.glob("*/spec.json")):
        folder = spec_path.parent
        if "demo" in folder.name.lower():
            continue
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        slug = str(spec.get("slug") or folder.name)
        work_dir = None
        if work_root:
            for cand in (work_root / f"{folder.name}-v2", work_root / folder.name, work_root / slug):
                if cand.is_dir():
                    work_dir = cand
                    break
        candidates.append(
            {
                "folder": folder.name,
                "slug": slug,
                "title": str(spec.get("title") or slug),
                "config_dir": str(folder),
                "work_dir": str(work_dir) if work_dir else None,
                "has_quizzes": (folder / "quizzes.json").is_file() or (folder / "quiz.json").is_file(),
                "has_research": (folder / "research.md").is_file(),
            }
        )
    return candidates
