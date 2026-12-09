"""Lay out slides, prepare posting copy and assemble a complete export."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from html import escape
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from .spec import load_spec, validate_spec

SIZES = {"4:5": (1080, 1350), "1:1": (1080, 1080)}
CAPTION_LIMITS = {
    "youtube_post": 10_000,
    "x": 280,
    "instagram": 2_200,
    "threads": 500,
    "facebook": 63_206,
}
X_SINGLE_WEIGHT_RANGES = ((0, 0x10FF), (0x2000, 0x200D), (0x2010, 0x201F), (0x2032, 0x2037))
WAITING = "Check the link in the description"


def _x_length(text: str, links: tuple[str, ...]) -> int:
    # Count the explicit video URLs at t.co length. Other text uses X's v3
    # single-weight ranges. Counting composite emoji by code point is conservative.
    if links:
        parts = re.split("(" + "|".join(map(re.escape, sorted(set(links), key=len, reverse=True))) + r")(?=\s|$)", text)
    else:
        parts = [text]
    return sum(
        23 if i % 2 else sum(
            1 if any(low <= ord(char) <= high for low, high in X_SINGLE_WEIGHT_RANGES) else 2
            for char in unicodedata.normalize("NFC", part)
        )
        for i, part in enumerate(parts)
    )


def _slide_text(slide: dict) -> str:
    lines = [slide["headline"], slide.get("body", ""), *slide.get("items", ())]
    lines.extend(f"{label} — {value}" for label, value in slide.get("rows", ()))
    if slide.get("source"):
        lines.append(slide["source"])
    return "\n".join(line for line in lines if line)


def captions(spec: dict) -> dict[str, str]:
    """Return the five validated captions using only supplied facts and URLs."""
    validate_spec(spec)
    long, short = spec["long_video"], spec["short_video"]
    cover = spec["slides"][0]
    lesson = (cover.get("body", "").strip() or cover["headline"].strip())
    if lesson[-1] not in ".?!":
        lesson += "."
    title_cta = f'Watch “{long["title"]}” and the Short “{short["title"]}” on {spec["brand"]}.'
    waiting = []
    if not long["url"]:
        waiting.append(f"Full video: {WAITING.lower()}.")
    if not short["url"]:
        waiting.append(f"Short: {WAITING.lower()}.")
    note = long["note"].strip()
    links = tuple(video["url"] for video in (long, short) if video["url"])
    tag = "".join(char for char in spec["topic"] if char.isalnum())
    hashtag = f"#{tag}" if tag and any(char.isalpha() for char in tag) else ""
    transcript = "\n\n".join(_slide_text(slide) for slide in spec["slides"][1:-1])

    paragraphs = {
        "youtube_post": (lesson, transcript, note, title_cta, *waiting),
        "x": (lesson, *(f"{label}: {video['url']}" for label, video in (("Full video", long), ("Short", short)) if video["url"]), *waiting, hashtag),
        "instagram": (lesson, note, title_cta, *waiting, hashtag),
        "threads": (lesson, note, title_cta, next(iter(links), ""), *waiting),
        "facebook": (lesson, note, title_cta, *links, *waiting),
    }
    result = {platform: "\n\n".join(part for part in parts if part) for platform, parts in paragraphs.items()}
    for platform, value in result.items():
        length = _x_length(value, links) if platform == "x" else len(value)
        if length > CAPTION_LIMITS[platform]:
            raise ValueError(f"{platform} caption exceeds {CAPTION_LIMITS[platform]:,} ({length:,})")
    return result


def _slide_markup(spec: dict, slide: dict, position: int, total: int, legacy: bool) -> str:
    kind, headline = slide["kind"], escape(slide["headline"])
    if kind == "cover" and "\n" in headline:
        lead, accent = headline.split("\n", 1)
        headline = f"{lead}<span>{accent}</span>"
    body = escape(slide.get("body", ""))
    if kind == "code":
        content = f"<pre><code>{body}</code></pre>"
    else:
        content = f'<p class="body">{body}</p>' if body else ""
    if kind == "bullets":
        content += "<ul>" + "".join(f"<li>{escape(item)}</li>" for item in slide["items"]) + "</ul>"
    if kind == "compare":
        content += "<dl>" + "".join(
            f"<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>"
            for label, value in slide["rows"]
        ) + "</dl>"
    if kind == "cta":
        for role, key in (("Full video", "long_video"), ("Short", "short_video")):
            video = spec[key]
            title = escape(video["title"])
            if video["url"]:
                title = f'<a href="{escape(video["url"], quote=True)}">{title}</a>'
            content += f'<div class="destination"><span>{role}</span>{title}</div>'
    if legacy and kind == "cover" and any(spec[key]["url"] for key in ("long_video", "short_video")):
        content += '<p class="link-cue">Video links in post</p>'

    source = f'<p class="source">{escape(slide["source"])}</p>' if slide.get("source") else ""
    dots = "".join('<i class="current"></i>' if index == position else "<i></i>" for index in range(1, total + 1))
    cue = '<span class="swipe">Swipe →</span>' if kind == "cover" else ""
    return (
        f'<article class="{kind}"><div class="content"><h1>{headline}</h1>{content}{source}</div>'
        f'<footer><span class="brand">{escape(spec["brand"])}</span>{cue}'
        f'<span class="dots" aria-label="Slide {position} of {total}">{dots}</span></footer></article>'
    )


def render_html(spec: dict, ratio: str) -> str:
    """Return a slide page. Select one card with ?ratio=4:5&slide=1 (one-based)."""
    validate_spec(spec)
    if ratio not in SIZES:
        raise ValueError("ratio must be 4:5 or 1:1")
    slides = spec["slides"]
    edits = {"full": slides, "x-legacy": [*slides[:3], slides[-1]]}
    templates = "".join(
        f'<template id="{edit}-{i}">{_slide_markup(spec, slide, i, len(deck), edit == "x-legacy")}</template>'
        for edit, deck in edits.items()
        for i, slide in enumerate(deck, 1)
    )
    tokens = {"TITLE": escape(spec["title"]), "RATIO": ratio, "SLIDES": templates}
    template = Path(__file__).with_name("slide.html").read_text(encoding="utf-8")
    return re.sub(r"\{\{(TITLE|RATIO|SLIDES)\}\}", lambda match: tokens[match[1]], template)


@dataclass(frozen=True)
class Capture:
    ratio: str
    edit: str
    position: int
    path: Path


def _posting_guide(spec: dict) -> str:
    total = len(spec["slides"])
    return f"""Manual posting guide for {spec['title']}

Use the PNGs in numeric order and paste the matching text from captions.json.
Until the spec has public video URLs the captions say “check the link in the description”;
add the URLs to the spec and rebuild to put the real links in. Use alt.txt for each image where the composer supports alt text.

YouTube Posts
Create an image post. Attach all {total} cards from 1x1/. The caption names both
videos and the channel. For a direct video attachment, create a separate Video post.

X
For the four-image collage use x-legacy/01.png through 04.png in order.
These are full deck slides 1, 2, 3 and {total}, with four-card progress dots.
If your composer supports all {total} photos, use 1x1/ for the full deck.
Paste the video URLs with the caption in the post body. Check the collage preview.

Instagram
Create a feed carousel with all cards from 4x5/ and preserve portrait orientation.
Check the cover in the grid preview. The caption uses video titles and the channel.
Add a bio-link CTA only if the matching URL is already set in the profile.

Threads
Attach the full 4x5/ deck. Paste the caption with its single video URL and select
“{spec['topic']}” as the native topic if available.

Facebook
Create a Page photo post with the full 1x1/ deck. Preview the multi-photo layout
and confirm the URLs are clickable in the post body. If the Page restricts links,
use the caption with the channel and video titles and remove the URL paragraphs.
"""


def build(spec_path: str | Path, out_dir: str | Path, render=None) -> Path:
    """Export to a new or empty directory and return the bundle ZIP path.

    A custom renderer receives the HTML string and an ordered list of Capture
    objects. It must write each requested PNG. Production uses local Chromium.
    """
    spec = load_spec(spec_path)
    copy = captions(spec)
    html = render_html(spec, "4:5")
    if render is None:
        from .chromium import render_chromium
        render = render_chromium

    out = Path(out_dir).absolute()
    if out.is_symlink() or (out.exists() and (not out.is_dir() or any(out.iterdir()))):
        raise ValueError(f"output must be a new or empty directory: {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".carousel-", dir=out.parent) as work:
        stage = Path(work) / "bundle"
        captures = []
        decks = [(ratio, "full", ratio.replace(":", "x"), len(spec["slides"])) for ratio in SIZES]
        decks.append(("1:1", "x-legacy", "x-legacy", 4))
        for ratio, edit, folder, count in decks:
            target = stage / folder
            target.mkdir(parents=True)
            captures.extend(Capture(ratio, edit, i, target / f"{i:02}.png") for i in range(1, count + 1))
        render(html, captures)
        for capture in captures:
            if not capture.path.is_file() or capture.path.stat().st_size == 0:
                raise RuntimeError(f"renderer did not produce {capture.path.relative_to(stage)}")

        (stage / "captions.json").write_text(json.dumps(copy, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (stage / "README.txt").write_text(_posting_guide(spec), encoding="utf-8")
        descriptions = [_slide_text(slide) for slide in spec["slides"]]
        descriptions[-1] += f"\nFull video: {spec['long_video']['title']}\nShort: {spec['short_video']['title']}"
        (stage / "alt.txt").write_text("\n\n".join(
            f"{i:02}. {description}" for i, description in enumerate(descriptions, 1)
        ) + "\n", encoding="utf-8")
        archive_name = f"{spec['slug']}.zip"
        files = sorted(path for path in stage.rglob("*") if path.is_file())
        with ZipFile(stage / archive_name, "w", compression=ZIP_DEFLATED) as archive:
            for path in files:
                archive.write(path, path.relative_to(stage))
        stage.rename(out)
    return out / archive_name
