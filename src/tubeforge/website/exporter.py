"""Reusable ProtoTech website content exporter and local bundle lifecycle manager.

- Uses the production ``tubeforge.pipeline.longform_tech.parse_script`` parser.
- Stores portable checkout-relative source paths in ``bundle.json``.
- Never fabricates absent GitHub file links or presents unverified forthcoming folders as runnable labs.
- Preserves editorial overrides, manual sections, and attached upload metadata across re-exports.
- Seeds and merges shared course manifests under external locks while recording genuine pre-merge
  base hashes for conflict-safe publishing and retries.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tubeforge.pipeline import longform_tech as lf
from tubeforge.website.article import build_article_markdown, parse_frontmatter
from tubeforge.website.contract import WebsiteContract, load_contract
from tubeforge.website.courses import (
    KNOWN_SERIES,
    build_course_episode_entry,
    build_initial_course_manifest,
    locked_course_file,
    manifest_digest,
    seed_and_merge_course_file,
)
from tubeforge.website.labs import build_labs
from tubeforge.website.models import ChapterRef, ContentBundle, EpisodeSourceBundle, SourceRef
from tubeforge.website.quizzes import build_quiz
from tubeforge.website.validator import (
    ValidationReport,
    _find_undeclared_lab_files,
    sha256_bytes,
    sha256_file,
    validate_bundle,
    validate_bundle_dir_with_snapshot,
)


_URL_EXTRACT_RE = re.compile(r"https?://[^\s)>]+")
_CHAPTER_LINE_RE = re.compile(r"^(?:(\d+:\d+(?::\d+)?)\s+)?(.+)$")


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "episode"


def _portable_path(path: Path | None, repo_root: Path | None) -> str:
    if path is None:
        return ""
    if repo_root is not None:
        try:
            rel = os.path.relpath(os.path.abspath(str(path)), os.path.abspath(str(repo_root)))
            if not rel.startswith(".."):
                return Path(rel).as_posix()
        except ValueError:
            pass
    return str(os.path.abspath(str(path)))


def resolve_source_path(raw: str, *, repo_root: Path | None = None) -> Path | None:
    if not raw:
        return None
    p = Path(raw)
    if p.is_absolute():
        return p
    if repo_root is not None:
        return repo_root / p
    return Path.cwd() / p


def _infer_series_and_episode(slug: str, spec: dict[str, Any]) -> tuple[str, str, str, int]:
    website_cfg = spec.get("website", {}) if isinstance(spec.get("website"), dict) else {}
    lower = slug.lower()

    if website_cfg.get("course_id"):
        cid = _slugify(str(website_cfg["course_id"]))
    elif lower.startswith("sd-ep") or "system-design" in lower:
        cid = "system-design"
    elif lower.startswith("dsa-day") or "dsa" in lower:
        cid = "dsa"
    elif "ai-" in lower or "llm" in lower or "rag" in lower:
        cid = "ai-engineering"
    else:
        cid = "prototech-deep-dives"

    if cid == "system-design-ai-era":
        cid = "system-design"
    elif cid == "dsa-ai-era":
        cid = "dsa"

    ep_num = website_cfg.get("episode_number")
    if ep_num is None:
        m = re.search(r"(?:ep|day)0*(\d+)", lower)
        ep_num = int(m.group(1)) if m else 1
    else:
        ep_num = max(1, int(ep_num))

    defaults = KNOWN_SERIES.get(cid)
    series_title = str(website_cfg.get("course_title") or (defaults.title if defaults else "ProtoTech Engineering Deep Dives"))
    category = str(website_cfg.get("category") or (defaults.category if defaults else "Engineering"))
    return cid, series_title, category, ep_num


def _parse_research_sources(research_md: str, description_extra: str = "") -> list[SourceRef]:
    seen: set[str] = set()
    sources: list[SourceRef] = []
    for raw in (research_md, description_extra):
        for line in raw.splitlines():
            stripped = line.strip().lstrip("-*• ").strip()
            if not stripped:
                continue
            for url in _URL_EXTRACT_RE.findall(stripped):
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
    parsed_beats = lf.parse_script(script_path)
    beats: list[dict[str, Any]] = []
    chapters: list[ChapterRef] = []
    seen_chaps: set[str] = set()
    for b in parsed_beats:
        if b.chapter and b.chapter not in seen_chaps:
            seen_chaps.add(b.chapter)
            chapters.append(ChapterRef(chapter_id=b.chapter, title=b.chapter_title or b.chapter))
        beats.append(
            {
                "index": b.index,
                "chapter": b.chapter,
                "chapter_title": b.chapter_title,
                "kind": b.kind,
                "params": b.params,
                "text": b.text,
            }
        )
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
                    out.append(
                        ChapterRef(
                            chapter_id=str(item.get("id") or f"c{idx:02d}"),
                            title=str(item.get("title") or "").strip(),
                            start_seconds=t,
                            timestamp=f"{s // 60}:{s % 60:02d}",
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
    youtube_playlist_id: str | None = None,
    article_file: Path | None = None,
    base_url: str = "https://prototech.co.in",
    repo_root: Path | None = None,
) -> EpisodeSourceBundle:
    """Gather all existing artifacts for a TubeForge long-form tech video without mutating them."""
    cfg_abs = Path(os.path.abspath(str(config_dir)))
    work_abs = Path(os.path.abspath(str(work_dir))) if work_dir else None
    spec_path = cfg_abs / "spec.json"
    if not spec_path.is_file():
        raise FileNotFoundError(f"spec.json not found in {cfg_abs}")
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    slug = _slugify(str(spec.get("slug") or cfg_abs.name))
    title = str(spec.get("title") or slug).strip()
    language = str(spec.get("language") or "en-US").strip()
    website_cfg = spec.get("website", {}) if isinstance(spec.get("website"), dict) else {}
    yt_cfg = spec.get("youtube", {}) if isinstance(spec.get("youtube"), dict) else {}

    series_id, series_title, category, ep_num = _infer_series_and_episode(slug, spec)
    episode_id = _slugify(str(website_cfg.get("episode_id") or slug))

    script_rel = str(spec.get("script") or "script.lf")
    script_text, beats, script_chapters = _parse_script_beats(cfg_abs / script_rel)
    chapters = _parse_chapters_from_work(work_abs, script_chapters)

    research_path = cfg_abs / "research.md"
    research_md = research_path.read_text(encoding="utf-8") if research_path.is_file() else ""
    sources = _parse_research_sources(research_md, str(spec.get("description_extra") or ""))

    proofs_path = cfg_abs / "proofs.py"
    proofs_py = proofs_path.read_text(encoding="utf-8") if proofs_path.is_file() else ""

    description_txt = ""
    if work_abs and (work_abs / "description.txt").is_file():
        description_txt = (work_abs / "description.txt").read_text(encoding="utf-8")

    quizzes_raw: dict[str, Any] | None = None
    for qname in ("quizzes.json", "quiz.json"):
        qpath = cfg_abs / qname
        if qpath.is_file():
            quizzes_raw = json.loads(qpath.read_text(encoding="utf-8"))
            break

    article_override_md: str | None = None
    chosen_article = article_file or (cfg_abs / "article.md" if (cfg_abs / "article.md").is_file() else None)
    if chosen_article and Path(chosen_article).is_file():
        article_override_md = Path(chosen_article).read_text(encoding="utf-8")

    series_defaults = KNOWN_SERIES.get(series_id)
    github_repo_url = str(
        website_cfg.get("github_repo_url") or (series_defaults.github_repo_url if series_defaults else "")
    ).strip() or None
    github_code_path = str(website_cfg.get("github_code_path") or "").strip() or None
    if not github_code_path:
        if series_id == "system-design":
            github_code_path = f"ep-{ep_num:02d}"
        elif series_id == "dsa":
            github_code_path = f"day-{ep_num:02d}"

    github_links: list[dict[str, str]] = []
    if isinstance(website_cfg.get("github_links"), list):
        for g in website_cfg["github_links"]:
            if isinstance(g, dict) and g.get("label") and g.get("url"):
                github_links.append({"label": str(g["label"]).strip(), "url": str(g["url"]).strip()})
    else:
        explicit_url = str(website_cfg.get("github_url") or "").strip()
        explicit_label = str(website_cfg.get("github_label") or "").strip()
        if explicit_url:
            github_links.append({"label": explicit_label or "Companion GitHub folder", "url": explicit_url})
        elif github_repo_url and github_code_path:
            github_links.append(
                {
                    "label": explicit_label or f"Companion GitHub folder ({github_code_path})",
                    "url": f"{github_repo_url.rstrip('/')}/tree/main/{github_code_path}",
                }
            )
        elif github_repo_url:
            github_links.append({"label": explicit_label or "Companion GitHub repository", "url": github_repo_url})

    github_lab_url = str(website_cfg.get("github_lab_url") or "").strip() or (
        github_links[0]["url"] if github_links else github_repo_url
    )
    github_quiz_url = str(website_cfg.get("github_quiz_url") or "").strip() or None

    vid = (youtube_video_id or str(website_cfg.get("youtube_video_id") or "").strip()) or None
    yt_url = f"https://www.youtube.com/watch?v={vid}" if vid else None
    playlist_id = (youtube_playlist_id or str(website_cfg.get("youtube_playlist_id") or "").strip()) or None

    prerequisites = list(
        website_cfg.get("prerequisites") or (list(series_defaults.prerequisites) if series_defaults else [])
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
        category=category,
        episode_number=ep_num,
        config_dir=cfg_abs,
        work_dir=work_abs,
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
        youtube_playlist_id=playlist_id,
        github_repo_url=github_repo_url,
        github_code_path=github_code_path,
        github_links=github_links,
        github_lab_url=github_lab_url,
        github_quiz_url=github_quiz_url,
        thumbnail_ref=str(website_cfg.get("cover") or "").strip() or None,
        quizzes_raw=quizzes_raw,
        difficulty=difficulty,
        prerequisites=prerequisites,
        related_articles=[_slugify(str(x)) for x in (website_cfg.get("related_live") or []) if str(x).strip()],
        tags=[str(t) for t in yt_cfg.get("tags", []) if str(t).strip()],
        summary=str(yt_cfg.get("summary") or "").strip(),
        learning_objectives=[str(x) for x in yt_cfg.get("learn", []) if str(x).strip()],
        publish_at=str(website_cfg.get("publish_at") or "").strip(),
        base_url=base_url,
        repo_root=repo_root,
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
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _load_editorial_overrides(bundle_dir: Path) -> dict[str, Any]:
    path = bundle_dir / "editorial-overrides.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _snapshot_repo_course(
    contract: WebsiteContract,
    course_id: str,
    episode_id: str,
) -> tuple[str, str | None, dict[str, Any] | None]:
    """Read the target repo's current course manifest under lock to record a genuine pre-merge base."""
    if not contract.repo_path:
        return "omit", None, None
    repo_course = contract.repo_path / contract.paths.courses_dir / f"{course_id}.json"
    if repo_course.is_symlink():
        return "omit", None, None
    if not repo_course.is_file():
        return "expect_absent", None, None
    with locked_course_file(repo_course):
        data = json.loads(repo_course.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return "omit", None, None
    ep = next((e for e in (data.get("episodes") or []) if isinstance(e, dict) and e.get("id") == episode_id), None)
    return "recorded_base", manifest_digest(data), ep


def export_bundle(
    source: EpisodeSourceBundle,
    export_root: Path,
    *,
    contract: WebsiteContract | None = None,
    repo_path: Path | str | None = None,
    require_youtube_id: bool = False,
    base_manifest: dict[str, Any] | None = None,
    expected_base_sha256: str | None = None,
) -> ExportResult:
    """Generate, validate, and persist a complete local ProtoTech website content bundle."""
    loaded_contract = contract or load_contract(repo_path)
    export_root = Path(os.path.abspath(str(export_root)))
    bundle_dir = export_root / source.slug
    bundle_dir.mkdir(parents=True, exist_ok=True)

    prev_meta: dict[str, Any] = {}
    prev_meta_path = bundle_dir / "bundle.json"
    if prev_meta_path.is_file():
        try:
            prev_meta = json.loads(prev_meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            prev_meta = {}

    if not source.youtube_video_id and prev_meta.get("youtube_video_id"):
        source.youtube_video_id = str(prev_meta["youtube_video_id"])
        source.youtube_url = f"https://www.youtube.com/watch?v={source.youtube_video_id}"
    if not source.youtube_playlist_id and prev_meta.get("youtube_playlist_id"):
        source.youtube_playlist_id = str(prev_meta["youtube_playlist_id"])
    if prev_meta.get("base_url") and source.base_url == "https://prototech.co.in":
        source.base_url = str(prev_meta["base_url"])

    editorial_overrides = _load_editorial_overrides(bundle_dir)
    existing_article_path = bundle_dir / "article.md"
    existing_markdown = existing_article_path.read_text(encoding="utf-8") if existing_article_path.is_file() else None
    if existing_markdown and not source.youtube_video_id:
        ex_fm, _ = parse_frontmatter(existing_markdown)
        if ex_fm.get("videoId"):
            source.youtube_video_id = str(ex_fm["videoId"])
            source.youtube_url = f"https://www.youtube.com/watch?v={source.youtube_video_id}"

    labs, component_requests = build_labs(source, loaded_contract)
    quiz = build_quiz(source, loaded_contract)

    frontmatter, article_markdown, is_authored = build_article_markdown(
        source,
        labs,
        quiz,
        existing_markdown=existing_markdown,
        editorial_overrides=editorial_overrides,
    )

    episode_entry = build_course_episode_entry(source, labs, quiz)
    incoming_course = build_initial_course_manifest(source, episode_entry)

    shared_course_path = export_root / "_courses" / f"{source.series_id}.json"
    shared_overrides_path = export_root / "_courses" / f"{source.series_id}.overrides.json"
    repo_seed_path = (
        loaded_contract.repo_path / loaded_contract.paths.courses_dir / f"{source.series_id}.json"
        if loaded_contract.repo_path
        else None
    )

    # Capture genuine repo pre-merge base under lock BEFORE merging
    repo_base_mode, repo_base_sha, repo_base_ep = _snapshot_repo_course(loaded_contract, source.series_id, source.episode_id)

    merged_course, pre_merge_sha, pre_merge_ep = seed_and_merge_course_file(
        shared_course_path,
        incoming_course,
        episode_entry=episode_entry,
        seed_from_path=repo_seed_path,
        overrides_path=shared_overrides_path,
        base_manifest=base_manifest,
        expected_base_sha256=expected_base_sha256,
    )

    portable_sources = {
        "config_dir": _portable_path(source.config_dir, source.repo_root),
        "work_dir": _portable_path(source.work_dir, source.repo_root),
    }

    bundle = ContentBundle(
        slug=source.slug,
        episode_id=source.episode_id,
        course_id=source.series_id,
        contract_status=loaded_contract.status,
        contract_verified=loaded_contract.verified,
        contract_fingerprint=loaded_contract.fingerprint,
        article_frontmatter=frontmatter,
        article_markdown=article_markdown,
        labs=labs,
        component_requests=component_requests,
        quiz=quiz,
        course_manifest=merged_course,
        course_episode_entry=episode_entry,
        youtube_pending=not bool(source.youtube_video_id),
        is_authored_article=is_authored,
        editorial_overrides=editorial_overrides,
        source_paths=portable_sources,
    )

    undeclared_labs = _find_undeclared_lab_files(bundle_dir, [lab.lab_id for lab in labs])
    report = validate_bundle(
        bundle,
        loaded_contract,
        require_youtube_id=require_youtube_id,
        existing_export_roots=[export_root],
        current_bundle_dir=bundle_dir,
        undeclared_lab_files=undeclared_labs,
    )

    written: list[str] = []
    file_hashes: dict[str, str] = {}

    article_path = bundle_dir / "article.md"
    article_tmp = article_path.with_name(f".article.{os.getpid()}.tmp")
    article_tmp.write_text(article_markdown, encoding="utf-8")
    os.replace(article_tmp, article_path)
    written.append("article.md")
    file_hashes["article.md"] = sha256_file(article_path)

    for lab in labs:
        rel = f"labs/{lab.lab_id}.json"
        _write_json(bundle_dir / rel, lab.to_manifest_dict())
        written.append(rel)
        file_hashes[rel] = sha256_file(bundle_dir / rel)

    for req in component_requests:
        rel = f"component-requests/{req.request_id}.json"
        _write_json(bundle_dir / rel, req.to_dict())
        written.append(rel)
        file_hashes[rel] = sha256_file(bundle_dir / rel)

    if quiz:
        rel = f"quizzes/{quiz.quiz_id}.json"
        _write_json(bundle_dir / rel, quiz.to_dict())
        written.append(rel)
        file_hashes[rel] = sha256_file(bundle_dir / rel)

    course_rel = f"courses/{source.series_id}.json"
    _write_json(bundle_dir / course_rel, merged_course)
    written.append(course_rel)
    file_hashes[course_rel] = sha256_file(bundle_dir / course_rel)

    patch_rel = "course-manifest-patch.json"
    _write_json(
        bundle_dir / patch_rel,
        {
            "course_id": source.series_id,
            "base_course_sha256": manifest_digest(merged_course),
            "pre_merge_course_sha256": pre_merge_sha,
            "pre_merge_episode": pre_merge_ep,
            "repo_base_mode": repo_base_mode,
            "repo_base_sha256": repo_base_sha,
            "repo_base_episode": repo_base_ep,
            "episode": episode_entry,
        },
    )
    written.append(patch_rel)
    file_hashes[patch_rel] = sha256_file(bundle_dir / patch_rel)

    val_rel = "validation-report.json"
    _write_json(bundle_dir / val_rel, report.to_dict())
    written.append(val_rel)

    bundle_meta = {
        "schema_version": 2,
        "slug": source.slug,
        "episode_id": source.episode_id,
        "title": frontmatter["title"],
        "course_id": source.series_id,
        "episode_number": source.episode_number,
        "base_url": source.base_url,
        "article_url": source.article_url,
        "course_url": source.course_url,
        "youtube_video_id": source.youtube_video_id,
        "youtube_url": source.youtube_url,
        "youtube_playlist_id": source.youtube_playlist_id,
        "youtube_pending": not bool(source.youtube_video_id),
        "github_repo_url": source.github_repo_url,
        "github_code_path": source.github_code_path,
        "github_links": source.github_links,
        "lab_ids": [lab.lab_id for lab in labs],
        "component_request_ids": [req.request_id for req in component_requests],
        "quiz_id": quiz.quiz_id if quiz else None,
        "is_authored_article": is_authored,
        "contract_status": loaded_contract.status,
        "contract_verified": loaded_contract.verified,
        "contract_fingerprint": loaded_contract.fingerprint,
        "validation_ok": report.ok,
        "review_queue": report.review_queue,
        "article_sha256": file_hashes["article.md"],
        "file_hashes": file_hashes,
        "generated_at": datetime.now(UTC).isoformat(),
        "source_paths": portable_sources,
        "files": sorted(written),
    }
    _write_json(bundle_dir / "bundle.json", bundle_meta)
    written.append("bundle.json")

    state_path = bundle_dir / "publish-state.json"
    prev_state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.is_file() else {}
    if not report.ok:
        lifecycle_status = "review_queue"
    elif prev_state.get("status") == "published" and prev_state.get("last_revision_sha"):
        lifecycle_status = "published_needs_update" if prev_meta.get("article_sha256") != file_hashes["article.md"] else "published"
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
        "contract_fingerprint": loaded_contract.fingerprint,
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
    playlist_id: str | None = None,
    repo_path: Path | str | None = None,
    repo_root: Path | None = None,
) -> ExportResult:
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    meta = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    source_paths = meta.get("source_paths") or {}
    config_dir = resolve_source_path(str(source_paths.get("config_dir") or ""), repo_root=repo_root)
    work_dir = resolve_source_path(str(source_paths.get("work_dir") or ""), repo_root=repo_root)
    if not config_dir or not config_dir.is_dir():
        raise FileNotFoundError(
            f"Episode config directory '{source_paths.get('config_dir')}' not found; pass --config explicitly or re-export from this checkout."
        )
    source = discover_longform_episode(
        config_dir,
        work_dir if (work_dir and work_dir.is_dir()) else None,
        youtube_video_id=video_id,
        youtube_playlist_id=playlist_id or meta.get("youtube_playlist_id"),
        base_url=str(meta.get("base_url") or "https://prototech.co.in"),
        repo_root=repo_root,
    )
    return export_bundle(source, bundle_dir.parent, repo_path=repo_path)


def load_bundle_state(bundle_dir: Path) -> dict[str, Any]:
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
    meta = json.loads((bundle_dir / "bundle.json").read_text(encoding="utf-8"))
    val = json.loads((bundle_dir / "validation-report.json").read_text(encoding="utf-8"))
    state = json.loads((bundle_dir / "publish-state.json").read_text(encoding="utf-8"))
    return {"bundle": meta, "validation": val, "publish_state": state}


def preview_bundle(bundle_dir: Path) -> dict[str, Any]:
    bundle_dir = Path(os.path.abspath(str(bundle_dir)))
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


def stage_release_files(
    bundle_dir: Path,
    output_dir: Path,
    *,
    contract: WebsiteContract | None = None,
    repo_path: Path | str | None = None,
    require_youtube_id: bool = False,
) -> dict[str, Any]:
    """Copy ONLY validated, declared release files into a fresh isolated output directory.

    Excludes stale undeclared lab JSON files and local ``component-requests/``, and enforces
    contract fingerprint matching when a verified ``prototech-content`` checkout is supplied.
    """
    loaded_contract = contract or load_contract(repo_path)
    out_path = Path(os.path.abspath(str(output_dir)))
    if out_path.is_symlink():
        raise ValueError(f"Release output directory must not be a symlink: {out_path}")
    if out_path.exists() and any(out_path.iterdir()):
        raise ValueError(f"Release output directory must be empty: {out_path}")

    report, snapshot = validate_bundle_dir_with_snapshot(
        bundle_dir,
        loaded_contract,
        require_youtube_id=require_youtube_id,
        verify_hashes=True,
        verify_contract_match=loaded_contract.verified,
    )
    if not report.ok or snapshot is None:
        summary = "; ".join(f"{e.code}: {e.message}" for e in report.errors[:4])
        raise ValueError(f"Bundle failed validation for release staging: {summary}")

    meta = snapshot.meta
    slug = str(meta["slug"])
    course_id = str(meta["course_id"])
    pairs: list[tuple[str, str]] = [("article.md", loaded_contract.paths.article_relpath(slug))]
    for lid in meta.get("lab_ids") or []:
        pairs.append((f"labs/{lid}.json", f"{loaded_contract.paths.labs_dir.rstrip('/')}/{lid}.json"))
    quiz_id = meta.get("quiz_id")
    if quiz_id:
        pairs.append((f"quizzes/{quiz_id}.json", f"{loaded_contract.paths.quizzes_dir.rstrip('/')}/{quiz_id}.json"))
    pairs.append((f"courses/{course_id}.json", f"{loaded_contract.paths.courses_dir.rstrip('/')}/{course_id}.json"))

    out_path.mkdir(parents=True, exist_ok=True)
    staged_files: list[dict[str, str]] = []
    for bundle_rel, dest_rel in pairs:
        raw = snapshot.approved_bytes[bundle_rel]
        dest = out_path / dest_rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
        staged_files.append({"bundle_rel": bundle_rel, "dest_rel": dest_rel, "sha256": sha256_bytes(raw)})

    manifest = {
        "slug": slug,
        "episode_id": str(meta["episode_id"]),
        "course_id": course_id,
        "contract_status": loaded_contract.status,
        "contract_verified": loaded_contract.verified,
        "contract_fingerprint": loaded_contract.fingerprint,
        "staged_files": staged_files,
        "excluded_undeclared_labs": list(snapshot.undeclared_lab_files),
    }
    _write_json(out_path / "release-manifest.json", manifest)
    return manifest


def backfill_candidates(config_root: Path, work_root: Path | None = None) -> list[dict[str, Any]]:
    config_root = Path(os.path.abspath(str(config_root)))
    candidates: list[dict[str, Any]] = []
    if not config_root.is_dir():
        return candidates
    for spec_path in sorted(config_root.glob("*/spec.json")):
        folder = spec_path.parent
        if "demo" in folder.name.lower():
            continue
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        slug = _slugify(str(spec.get("slug") or folder.name))
        work_dir = None
        if work_root:
            wr = Path(os.path.abspath(str(work_root)))
            for cand in (wr / f"{folder.name}-v2", wr / folder.name, wr / slug):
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
