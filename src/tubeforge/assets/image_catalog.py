"""Content-addressed image library: save every generated or downloaded image once and reuse it.

Layout (default root ``data/library/images``, override with ``TUBEFORGE_IMAGE_LIBRARY``)::

    <root>/<sha256[:2]>/<sha256>.<ext>   the image bytes (never modified)
    <root>/index.sqlite3                 one row per sha256 (stdlib sqlite3, WAL)
    <root>/.thumbs/<sha256>.jpg          lazily built 320 px previews

Nothing here calls an AI or stock provider. ``get_by_prompt_hash`` lets a caller ask "did I already generate
this prompt?" before spending anything.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import threading
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Iterable

SOURCES = ("ai", "stock", "upload")
MEDIA_TYPES = ("image", "video")
CATEGORIES = ("mahabharat", "tech", "other")
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".webm", ".mkv"}
MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS
THUMB_SIZE = 320
_SHA = re.compile(r"^[0-9a-f]{64}$")
_COLUMNS = ("sha256", "path", "width", "height", "source", "provider", "model", "prompt", "prompt_hash", "search_query", "source_url",
            "licence", "creator", "attribution", "tags", "topic", "created_at", "used_by", "original_name", "media_type", "duration_seconds", "category", "character")


def canonical_asset_name(series: str, episode: int | str, scene_id: str, slug: str, ext: str) -> str:
    """Standard reusable filename for images and video clips (e.g. mahabharata_ep11_s3_parashara_blessing.mp4)."""
    clean = lambda s: re.sub(r"[^a-z0-9]+", "_", str(s).casefold()).strip("_") or "item"
    ep_str = f"ep{int(episode):02d}" if isinstance(episode, int) or str(episode).isdigit() else clean(episode)
    suffix = ext if ext.startswith(".") else f".{ext}"
    return f"{clean(series)}_{ep_str}_{clean(scene_id)}_{clean(slug)}{suffix.lower()}"


def video_probe(path: Path) -> tuple[int | None, int | None, float | None]:
    """Return (width, height, duration_seconds) for a video file via ffprobe, or (None, None, None)."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration", "-of", "json", str(path)],
            capture_output=True, text=True, check=True, timeout=15,
        )
        data = json.loads(out.stdout)
        stream = (data.get("streams") or [{}])[0]
        w = int(stream["width"]) if stream.get("width") else None
        h = int(stream["height"]) if stream.get("height") else None
        dur_raw = (data.get("format") or {}).get("duration")
        dur = round(float(dur_raw), 2) if dur_raw is not None else None
        return w, h, dur
    except Exception:
        return None, None, None


def default_root() -> Path:
    return Path(os.environ.get("TUBEFORGE_IMAGE_LIBRARY") or "data/library/images")


def normalise_prompt(prompt: str) -> str:
    return " ".join(prompt.lower().split())


def prompt_hash(prompt: str, model: str | None = None) -> str:
    """Stable hash of a prompt (case/space-insensitive), optionally scoped to a model."""
    return hashlib.sha256(f"{model or ''}\n{normalise_prompt(prompt)}".encode()).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def image_size(path: Path) -> tuple[int | None, int | None]:
    try:
        from PIL import Image
        with Image.open(path) as image:
            return image.size
    except Exception:
        pass
    try:  # PNG header fallback when Pillow is unavailable
        head = path.read_bytes()[:24]
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
    except OSError:
        pass
    return None, None


@dataclass
class ImageRecord:
    sha256: str
    path: str
    width: int | None = None
    height: int | None = None
    source: str = "upload"
    provider: str | None = None
    model: str | None = None
    prompt: str | None = None
    prompt_hash: str | None = None
    search_query: str | None = None
    source_url: str | None = None
    licence: str | None = None
    creator: str | None = None
    attribution: str | None = None
    tags: list[str] = field(default_factory=list)
    topic: str | None = None
    created_at: str = ""
    used_by: list[str] = field(default_factory=list)
    original_name: str | None = None
    media_type: str = "image"
    duration_seconds: float | None = None
    category: str = "other"
    character: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _row(row: sqlite3.Row) -> ImageRecord:
    data = dict(row)
    data["tags"] = json.loads(data["tags"] or "[]")
    data["used_by"] = json.loads(data["used_by"] or "[]")
    data.setdefault("media_type", "image")
    data.setdefault("duration_seconds", None)
    return ImageRecord(**data)


def _clean_tags(tags: Iterable[str] | str | None) -> list[str]:
    if tags is None:
        return []
    if isinstance(tags, str):
        tags = tags.split(",")
    seen: list[str] = []
    for tag in tags:
        tag = str(tag).strip().lower()
        if tag and tag not in seen:
            seen.append(tag)
    return seen


class ImageCatalog:
    def __init__(self, root: Path | str | None = None):
        self.root = Path(root) if root is not None else default_root()
        self._lock = threading.Lock()

    # -- storage ---------------------------------------------------------------------------------------------
    def _connect(self) -> sqlite3.Connection:
        self.root.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.root / "index.sqlite3", timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS images (sha256 TEXT PRIMARY KEY, path TEXT NOT NULL, width INTEGER, height INTEGER, source TEXT NOT NULL,"
            " provider TEXT, model TEXT, prompt TEXT, prompt_hash TEXT, search_query TEXT, source_url TEXT, licence TEXT, creator TEXT,"
            " attribution TEXT, tags TEXT NOT NULL DEFAULT '[]', topic TEXT, created_at TEXT NOT NULL, used_by TEXT NOT NULL DEFAULT '[]',"
            " original_name TEXT, media_type TEXT NOT NULL DEFAULT 'image', duration_seconds REAL)")
        existing_cols = {r[1] for r in connection.execute("PRAGMA table_info(images)").fetchall()}
        for column, definition in (("media_type", "TEXT NOT NULL DEFAULT 'image'"), ("duration_seconds", "REAL"),
                                   ("category", "TEXT NOT NULL DEFAULT 'other'"), ("character", "TEXT")):
            if column not in existing_cols:
                try:
                    connection.execute(f"ALTER TABLE images ADD COLUMN {column} {definition}")
                except sqlite3.OperationalError as error:   # another request added it first
                    if "duplicate column" not in str(error):
                        raise
        if "category" not in existing_cols:
            connection.execute("UPDATE images SET category=CASE WHEN lower(coalesce(topic,'') || ' ' || tags || ' ' || coalesce(original_name,'')) LIKE '%mahabharat%' THEN 'mahabharat' WHEN lower(coalesce(topic,'') || ' ' || tags || ' ' || coalesce(original_name,'')) LIKE '%tech%' THEN 'tech' ELSE 'other' END")
        connection.execute("CREATE TABLE IF NOT EXISTS character_designs (name TEXT PRIMARY KEY COLLATE NOCASE, category TEXT NOT NULL, description TEXT NOT NULL, fixed_traits TEXT NOT NULL, reference_sha256s TEXT NOT NULL)")
        connection.execute("CREATE INDEX IF NOT EXISTS images_prompt_hash ON images(prompt_hash)")
        return connection

    @contextlib.contextmanager
    def _db(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def abs_path(self, record: ImageRecord) -> Path:
        return self.root / record.path

    # -- API -------------------------------------------------------------------------------------------------
    def add(self, path: Path | str, meta: dict[str, Any] | None = None) -> tuple[ImageRecord, bool]:
        """Copy ``path`` into the library (once) and return ``(record, created)``.

        Idempotent by sha256: re-adding the same bytes returns the existing record. Metadata that the existing
        record lacks (prompt, licence, ...) is filled in; existing values are never overwritten. ``meta`` keys:
        source, provider, model, prompt, search_query, source_url, licence, creator, attribution, tags, topic, used_by.
        """
        meta = dict(meta or {})
        source_file = Path(path)
        ext_lower = source_file.suffix.lower()
        if ext_lower not in MEDIA_EXTENSIONS or not source_file.is_file():
            raise ValueError(f"not a supported image or video file: {source_file}")
        media_type = "video" if ext_lower in VIDEO_EXTENSIONS else "image"
        source = meta.get("source") or "upload"
        if source not in SOURCES:
            raise ValueError(f"source must be one of {SOURCES}")
        digest = file_sha256(source_file)
        extension = ".jpg" if ext_lower == ".jpeg" else ext_lower
        relative = f"{digest[:2]}/{digest}{extension}"
        destination = self.root / relative
        with self._lock, self._db() as connection:
            existing = connection.execute("SELECT * FROM images WHERE sha256=?", (digest,)).fetchone()
            if existing is not None:
                record = _row(existing)
                updates = self._fill(record, meta)
                if updates:
                    sets = ", ".join(f"{key}=?" for key in updates)
                    connection.execute(f"UPDATE images SET {sets} WHERE sha256=?", (*updates.values(), digest))
                return self.get(digest, connection), False
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                temporary = destination.with_suffix(destination.suffix + ".part")
                shutil.copyfile(source_file, temporary)
                os.replace(temporary, destination)
            if media_type == "video":
                width, height, duration_seconds = video_probe(destination)
            else:
                width, height = image_size(destination)
                duration_seconds = None
            prompt = meta.get("prompt")
            record = ImageRecord(
                sha256=digest, path=relative, width=width, height=height, source=source, provider=meta.get("provider"), model=meta.get("model"),
                prompt=prompt, prompt_hash=prompt_hash(prompt, meta.get("model")) if prompt else None, search_query=meta.get("search_query"),
                source_url=meta.get("source_url"), licence=meta.get("licence"), creator=meta.get("creator"), attribution=meta.get("attribution"),
                tags=_clean_tags(meta.get("tags")), topic=meta.get("topic"), created_at=datetime.now(UTC).isoformat(timespec="seconds"),
                used_by=_clean_tags_keep_case(meta.get("used_by")), original_name=meta.get("original_name") or source_file.name,
                media_type=media_type, duration_seconds=duration_seconds,
                category=category_for(meta.get("category") or meta.get("topic") or " ".join([str(meta.get("original_name") or source_file.name), *(_clean_tags(meta.get("tags")))])), character=meta.get("character"))
            values = record.as_dict()
            values["tags"] = json.dumps(record.tags)
            values["used_by"] = json.dumps(record.used_by)
            connection.execute(f"INSERT INTO images ({', '.join(_COLUMNS)}) VALUES ({', '.join('?' for _ in _COLUMNS)})", [values[c] for c in _COLUMNS])
            return record, True

    @staticmethod
    def _fill(record: ImageRecord, meta: dict[str, Any]) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        for key in ("provider", "model", "prompt", "search_query", "source_url", "licence", "creator", "attribution", "topic", "character"):
            if meta.get(key) and not getattr(record, key):
                updates[key] = meta[key]
        if updates.get("prompt"):
            updates["prompt_hash"] = prompt_hash(updates["prompt"], meta.get("model") or record.model)
        tags = _clean_tags(record.tags + _clean_tags(meta.get("tags")))
        if tags != record.tags:
            updates["tags"] = json.dumps(tags)
        used = _merge(record.used_by, _clean_tags_keep_case(meta.get("used_by")))
        if used != record.used_by:
            updates["used_by"] = json.dumps(used)
        return updates

    def get(self, sha: str, connection: sqlite3.Connection | None = None) -> ImageRecord | None:
        if not _SHA.match(sha or ""):
            return None
        owned = connection is None
        connection = connection or self._connect()
        try:
            row = connection.execute("SELECT * FROM images WHERE sha256=?", (sha,)).fetchone()
            return _row(row) if row else None
        finally:
            if owned:
                connection.close()

    def get_by_prompt_hash(self, digest: str) -> ImageRecord | None:
        """Newest image previously generated for this prompt hash (see ``prompt_hash``); None means it must be generated."""
        with self._db() as connection:
            row = connection.execute("SELECT * FROM images WHERE prompt_hash=? ORDER BY created_at DESC LIMIT 1", (digest,)).fetchone()
        return _row(row) if row else None

    @staticmethod
    def _where(text, tags, source, topic, media_type=None, category=None) -> tuple[str, list]:
        clauses, args = [], []
        if source:
            clauses.append("source=?")
            args.append(source)
        if media_type:
            clauses.append("media_type=?")
            args.append(media_type)
        if category:
            clauses.append("category=?")
            args.append(category)
        if topic:
            clauses.append("lower(topic)=?")
            args.append(topic.lower())
        for term in (text or "").lower().split():
            like = f"%{term.replace('%', '').replace('_', '')}%"
            clauses.append("(lower(coalesce(prompt,'')||' '||coalesce(search_query,'')||' '||coalesce(topic,'')||' '||tags||' '||coalesce(creator,'')"
                           "||' '||coalesce(licence,'')||' '||coalesce(original_name,'')||' '||coalesce(provider,'')||' '||coalesce(media_type,'')) LIKE ?)")
            args.append(like)
        for tag in _clean_tags(tags):
            clauses.append("tags LIKE ?")
            args.append(f'%"{tag.replace("%", "")}"%')
        return (("WHERE " + " AND ".join(clauses)) if clauses else ""), args

    def find(self, text: str | None = None, tags: Iterable[str] | str | None = None, source: str | None = None, topic: str | None = None,
             limit: int = 200, offset: int = 0, media_type: str | None = None, category: str | None = None) -> list[ImageRecord]:
        """Filter by free text (prompt, query, topic, tags, creator, licence, name), all ``tags``, ``source``, ``topic``, and ``media_type``."""
        where, args = self._where(text, tags, source, topic, media_type, category)
        with self._db() as connection:
            rows = connection.execute(f"SELECT * FROM images {where} ORDER BY created_at DESC, sha256 LIMIT ? OFFSET ?",
                                      (*args, max(1, min(limit, 1000000)), max(0, offset))).fetchall()
        return [_row(row) for row in rows]

    def count(self, text: str | None = None, tags: Iterable[str] | str | None = None, source: str | None = None, topic: str | None = None,
              media_type: str | None = None, category: str | None = None) -> int:
        where, args = self._where(text, tags, source, topic, media_type, category)
        with self._db() as connection:
            return connection.execute(f"SELECT count(*) FROM images {where}", args).fetchone()[0]

    def designs(self) -> list[dict[str, Any]]:
        with self._db() as connection:
            rows = connection.execute("SELECT * FROM character_designs ORDER BY name COLLATE NOCASE").fetchall()
        return [{**dict(row), "fixed_traits": json.loads(row["fixed_traits"]),
                 "reference_sha256s": json.loads(row["reference_sha256s"])} for row in rows]

    def save_design(self, data: dict[str, Any]) -> dict[str, Any]:
        name = str(data.get("name", "")).strip()
        category = data.get("category")
        description = str(data.get("description", "")).strip()
        traits = data.get("fixed_traits")
        refs = data.get("reference_sha256s")
        if not name or len(name) > 120 or category not in CATEGORIES or len(description) > 4000:
            raise ValueError("A name and valid category are required; description must be at most 4000 characters")
        if not isinstance(traits, list) or len(traits) > 50 or any(not isinstance(x, str) or not x.strip() or len(x) > 500 for x in traits):
            raise ValueError("Fixed traits must be a list of nonempty text values")
        if not isinstance(refs, list) or len(refs) > 50 or any(not isinstance(x, str) or not _SHA.fullmatch(x) for x in refs):
            raise ValueError("Reference images must be SHA-256 identifiers")
        with self._db() as connection:
            for sha in refs:
                row = connection.execute("SELECT media_type FROM images WHERE sha256=?", (sha,)).fetchone()
                if row is None or row["media_type"] != "image":
                    raise ValueError("Each reference must be an image in the media library")
            connection.execute("INSERT INTO character_designs VALUES (?, ?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET category=excluded.category, description=excluded.description, fixed_traits=excluded.fixed_traits, reference_sha256s=excluded.reference_sha256s", (name, category, description, json.dumps([x.strip() for x in traits], ensure_ascii=False), json.dumps(list(dict.fromkeys(refs)))))
        return next(d for d in self.designs() if d["name"].casefold() == name.casefold())

    def mark_used(self, sha: str, who: str) -> ImageRecord | None:
        """Record that job/video ``who`` used this image. Idempotent."""
        with self._lock, self._db() as connection:
            record = self.get(sha, connection)
            if record is None:
                return None
            used = _merge(record.used_by, [who])
            connection.execute("UPDATE images SET used_by=? WHERE sha256=?", (json.dumps(used), sha))
            record.used_by = used
            return record

    def thumbnail(self, sha: str) -> Path | None:
        """Path of a cached JPEG preview (built on first request), or None when the image is unknown/unreadable."""
        record = self.get(sha)
        if record is None:
            return None
        original = self.abs_path(record)
        if not original.is_file():
            return None
        target = self.root / ".thumbs" / f"{sha}.jpg"
        if target.is_file():
            return target
        if record.media_type == "video":
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                temporary = target.with_suffix(".part.jpg")
                subprocess.run(
                    ["ffmpeg", "-hide_banner", "-v", "error", "-y", "-ss", "0.5", "-i", str(original),
                     "-vf", f"scale={THUMB_SIZE}:-2:force_original_aspect_ratio=decrease", "-frames:v", "1", "-q:v", "4", str(temporary)],
                    check=True, timeout=20,
                )
                os.replace(temporary, target)
                return target
            except Exception:
                return None
        try:
            from PIL import Image
            target.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(original) as image:
                image = image.convert("RGB")
                image.thumbnail((THUMB_SIZE, THUMB_SIZE))
                temporary = target.with_suffix(".part")
                image.save(temporary, format="JPEG", quality=82)
            os.replace(temporary, target)
            return target
        except Exception:
            return None

    def export_json(self) -> list[dict[str, Any]]:
        return [record.as_dict() for record in self.find(limit=1000000)]


def _clean_tags_keep_case(values: Iterable[str] | str | None) -> list[str]:
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    return _merge([], [str(v).strip() for v in values if str(v).strip()])


def _merge(left: list[str], right: list[str]) -> list[str]:
    out = list(left)
    for item in right:
        if item not in out:
            out.append(item)
    return out


# Finished videos carry no category, so it is read from the title. Hindi Mahabharata
# episodes and tech titles rarely contain the words "mahabharat" or "tech".
_MAHABHARAT = re.compile(r"mahabharat|महाभारत|shantanu|शंतनु|bhishma|भीष्म|devavrata|देवव्रत|"
                         r"गंगा अपने बच्चों|आठवें (?:पुत्र|बच्चे)")
_TECH = re.compile(r"(?<![a-z])(?:tech|system design|dsa|software|code|git|php|docker|server|api|apis|"
                   r"database|python|laravel|rust|railway|observability|jwts?|obsidian|copilot|"
                   r"log line|apps?|windows)(?![a-z])")


def category_for(value: str) -> str:
    value = str(value).casefold()
    if _MAHABHARAT.search(value):
        return "mahabharat"
    if _TECH.search(value):
        return "tech"
    return "other"


def matching_designs(text: str, catalog: ImageCatalog | None = None) -> list[dict[str, Any]]:
    return [d for d in (catalog or ImageCatalog()).designs()
            if re.search(r"(?<!\w)" + re.escape(d["name"]) + r"(?!\w)", text, re.IGNORECASE)]


def design_references(designs: list[dict[str, Any]], catalog: ImageCatalog | None = None) -> tuple[str, ...]:
    """Library files of the saved reference pictures, to attach to the image tool (at most four)."""
    catalog = catalog or ImageCatalog()
    paths: list[str] = []
    for sha in dict.fromkeys(sha for design in designs for sha in design["reference_sha256s"]):
        record = catalog.get(sha)
        if record and catalog.abs_path(record).is_file():
            paths.append(str(catalog.abs_path(record).resolve()))
    return tuple(paths[:4])


def design_prompt(text: str, catalog: ImageCatalog | None = None) -> tuple[str, list[dict[str, Any]]]:
    designs = matching_designs(text, catalog)
    if not designs:
        return text, designs
    details = [f"{d['name']} ({d['category']}): {d['description']}; fixed traits: {', '.join(d['fixed_traits'])}; reference image SHA-256: {', '.join(d['reference_sha256s']) or 'none'}" for d in designs]
    return text + "\nCharacter designs (preserve these fixed traits):\n" + "\n".join(details), designs
