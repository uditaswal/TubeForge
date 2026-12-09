"""Validate structured slide copy before creating any output."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlsplit

KINDS = {"cover", "stat", "bullets", "compare", "code", "cta"}
SLIDE_TEXT_LIMIT = 350


def _text(value, field: str, limit: int | None = None, *, optional: bool = False) -> str:
    if not isinstance(value, str) or (not optional and not value.strip()):
        raise ValueError(f"{field} must be text" + ("" if optional else " and cannot be empty"))
    if re.search(r"[\x00-\x08\x0b-\x1f\x7f\ud800-\udfff]", value):
        raise ValueError(f"{field} contains an unsupported character")
    if limit is not None and len(value) > limit:
        raise ValueError(f"{field} exceeds {limit} characters")
    return value


def _object_fields(value, field: str, required: set[str], optional: set[str] = frozenset()) -> None:
    if not isinstance(value, dict) or not required <= value.keys() <= required | optional:
        raise ValueError(f"{field} requires {', '.join(sorted(required))}; optional: {', '.join(sorted(optional))}")


def _list(value, field: str, minimum: int, maximum: int) -> None:
    if not isinstance(value, list) or not minimum <= len(value) <= maximum:
        raise ValueError(f"{field} must be a list with {minimum} to {maximum} entries")


def _validate_video(video, field: str, *, long: bool) -> None:
    fields = {"title", "url"}
    _object_fields(video, field, fields | {"note"} if long else fields)
    _text(video["title"], f"{field}.title", 150)
    if long:
        _text(video["note"], f"{field}.note", optional=True)
    url = _text(video["url"], f"{field}.url", optional=True)
    if url:
        try:
            parts = urlsplit(url)
            if (
                parts.scheme in {"http", "https"}
                and parts.hostname
                and not parts.username
                and parts.password is None
                and not re.search(r"""[\s<>"'\\]""", url)
                and "." in parts.hostname
            ):
                return
        except ValueError:
            pass
        raise ValueError(f"{field}.url must be an absolute HTTP(S) URL or empty")


def _validate_slide(slide, field: str, video_titles: tuple[str, str]) -> None:
    if not isinstance(slide, dict) or not isinstance(slide.get("kind"), str) or slide["kind"] not in KINDS:
        raise ValueError(f"{field}.kind must be one of {', '.join(sorted(KINDS))}")
    kind = slide["kind"]
    content_field = {"bullets": "items", "compare": "rows"}.get(kind, "body")
    required = {"kind", "headline"}
    if kind not in {"cover", "cta"}:
        required.add(content_field)
    _object_fields(slide, field, required, {"body", "source"} - required)

    headline = _text(slide["headline"], f"{field}.headline", 85)
    body = _text(slide.get("body", ""), f"{field}.body", 160, optional="body" not in required)
    source = _text(slide.get("source", ""), f"{field}.source", 95, optional=True)
    copy = [headline, body, source]
    if kind == "bullets":
        _list(slide["items"], f"{field}.items", 1, 4)
        copy.extend(_text(item, f"{field}.items[{i}]", 80) for i, item in enumerate(slide["items"], 1))
    if kind == "compare":
        _list(slide["rows"], f"{field}.rows", 1, 3)
        for i, row in enumerate(slide["rows"], 1):
            row_field = f"{field}.rows[{i}]"
            _list(row, row_field, 2, 2)
            copy.extend((_text(row[0], f"{row_field}[label]", 24), _text(row[1], f"{row_field}[value]", 30)))
    if kind == "code":
        lines = body.splitlines()
        if len(lines) > 4 or any(len(line.expandtabs(2)) > 29 for line in lines):
            raise ValueError(f"{field}.body allows up to 4 code lines of 29 columns")
    if kind == "cta":
        copy.extend(video_titles)
    if sum(map(len, copy)) > SLIDE_TEXT_LIMIT:
        raise ValueError(f"{field} exceeds {SLIDE_TEXT_LIMIT} characters of slide copy")


def validate_spec(spec: dict) -> None:
    """Raise ValueError for an invalid deck or over-budget slide."""
    _object_fields(spec, "spec", {"slug", "title", "brand", "topic", "long_video", "short_video", "slides"})
    slug = _text(spec["slug"], "slug", 64)
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("slug must contain lowercase letters, digits and hyphen separators")
    _text(spec["title"], "title", 150)
    _text(spec["brand"], "brand", 24)
    _text(spec["topic"], "topic", 32)
    _validate_video(spec["long_video"], "long_video", long=True)
    _validate_video(spec["short_video"], "short_video", long=False)
    slides = spec["slides"]
    _list(slides, "slides", 5, 10)
    titles = (spec["long_video"]["title"], spec["short_video"]["title"])
    for i, slide in enumerate(slides, 1):
        _validate_slide(slide, f"slide {i}", titles)
    if slides[0]["kind"] != "cover" or any(slide["kind"] == "cover" for slide in slides[1:]):
        raise ValueError("the first slide must be the only cover")
    if slides[-1]["kind"] != "cta" or any(slide["kind"] == "cta" for slide in slides[:-1]):
        raise ValueError("the last slide must be the only cta")


def load_spec(path: str | Path) -> dict:
    """Read and validate a UTF-8 JSON deck."""
    spec = json.loads(Path(path).read_text(encoding="utf-8"))
    validate_spec(spec)
    return spec
