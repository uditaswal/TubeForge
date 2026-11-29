"""Validate a reference bundle's sha256sum manifest before import."""
from __future__ import annotations

import hashlib
import re
from pathlib import Path, PurePosixPath

_LINE = re.compile(r"^([0-9a-fA-F]{64}) [ *](.+)$")


def verify_manifest(folder: Path) -> dict[str, str]:
    """Return verified relative paths and hashes; reject traversal, links and mismatches.

    Only files listed in SHA256SUMS are verified. Callers must not represent other
    files in the bundle as having been verified by the supplier's manifest.
    """
    folder = Path(folder)
    entries: dict[str, str] = {}
    for line in (folder / "SHA256SUMS").read_text(encoding="utf-8").splitlines():
        match = _LINE.fullmatch(line)
        if not match:
            raise ValueError("invalid SHA256SUMS line")
        expected, name = match.groups()
        relative = PurePosixPath(name)
        if relative.is_absolute() or any(part in {"", ".", ".."} for part in name.split("/")) or not relative.parts or name in entries:
            raise ValueError(f"unsafe or duplicate manifest path: {name!r}")
        path = folder
        for part in relative.parts:
            path = path / part
            if path.is_symlink():
                raise ValueError(f"symlink in manifest path: {name!r}")
        if not path.is_file():
            raise ValueError(f"missing manifest file: {name!r}")
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected.lower():
            raise ValueError(f"checksum mismatch: {name!r}")
        entries[name] = digest.hexdigest()
    if not entries:
        raise ValueError("SHA256SUMS is empty")
    return entries
