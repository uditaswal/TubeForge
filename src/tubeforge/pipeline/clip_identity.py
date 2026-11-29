"""Source-time identity for a clip, independent of filenames and encoded bytes."""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.parse import urlsplit

VERSION = "source-range-clip-v1"
IDENTITY_FIELDS = ("clip_id", "identity_version", "source_identity", "anchor_ranges_us")
_YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}


def source_identity(metadata: dict) -> str:
    parsed = urlsplit(str(metadata.get("webpage_url") or metadata.get("url") or ""))
    host = (parsed.hostname or "").lower().removeprefix("www.")
    external_id = str(metadata.get("id") or "").strip()
    if not host or not external_id:
        raise ValueError("stable clip identity requires a source host and source id")
    namespace = "youtube" if host in _YOUTUBE_HOSTS else host
    return namespace + ":" + external_id


def _micros(value) -> int:
    if isinstance(value, bool):
        raise ValueError("invalid clip timestamp")
    try:
        parts = str(value).split(":")
        if len(parts) > 3:
            raise ValueError("invalid clip timestamp")
        numbers = [Decimal(part) for part in parts]
        if any(not item.is_finite() or item < 0 for item in numbers):
            raise ValueError("invalid clip timestamp")
        if len(numbers) > 1 and (any(item != item.to_integral_value() for item in numbers[:-1])
                                 or any(item >= 60 for item in numbers[1:])):
            raise ValueError("invalid clip timestamp")
        seconds = sum(item * (60 ** index) for index, item in enumerate(reversed(numbers)))
        return int((seconds * 1_000_000).quantize(Decimal(1), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError, OverflowError) as error:
        raise ValueError("invalid clip timestamp") from error


def _clip_id(source: str, ranges: list) -> str:
    content = json.dumps([VERSION, source, ranges], separators=(",", ":"), ensure_ascii=True)
    return "clip-" + hashlib.sha256(content.encode()).hexdigest()


def identity(metadata: dict, candidate: dict) -> dict:
    """Anchor to ordered proposed source ranges, before padding or render cleanup."""
    source = source_identity(metadata)
    ranges = candidate.get("source_ranges")
    if ranges is None:
        ranges = [(candidate.get("start_time"), candidate.get("end_time"))]
    if not isinstance(ranges, (list, tuple)) or not ranges:
        raise ValueError("stable clip identity requires source ranges")
    normalized = []
    for item in ranges:
        if not isinstance(item, (list, tuple)) or len(item) != 2:
            raise ValueError("invalid clip source range")
        start, end = (_micros(value) for value in item)
        if end <= start:
            raise ValueError("invalid clip source range")
        normalized.append([start, end])
    return {"clip_id": _clip_id(source, normalized), "identity_version": VERSION,
            "source_identity": source, "anchor_ranges_us": normalized}


def inherited_identity(entry: dict, metadata: dict) -> dict:
    """Validate a saved anchor; edits must never recompute it from edited ranges."""
    if not any(key in entry for key in IDENTITY_FIELDS):
        return identity(metadata, entry["candidate"])
    if any(key not in entry for key in IDENTITY_FIELDS):
        raise ValueError("incomplete saved clip identity")
    ranges = entry["anchor_ranges_us"]
    if (entry["identity_version"] != VERSION or entry["source_identity"] != source_identity(metadata)
            or not isinstance(ranges, list) or not ranges
            or any(not isinstance(pair, list) or len(pair) != 2
                   or any(type(value) is not int or value < 0 for value in pair)
                   or pair[1] <= pair[0] for pair in ranges)
            or entry["clip_id"] != _clip_id(entry["source_identity"], ranges)):
        raise ValueError("saved clip identity changed")
    return {key: entry[key] for key in IDENTITY_FIELDS}
