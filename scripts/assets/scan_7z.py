"""Structural scan of a .7z archive with the same rules as scan_zip.py (needs py7zr; run it from a separate venv).

Usage: <venv>/bin/python -I scripts/assets/scan_7z.py ARCHIVE.7z REPORT.json

Lists entries without extracting: path traversal/absolute names, symlinks, encryption, executable/script/macro
types, nested archives. Content sniffing of risky entries happens after extraction (sniff_tree.py).
"""
from __future__ import annotations

import json
import shutil
import sys
from collections import Counter
from pathlib import Path, PurePosixPath

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_zip import ARCHIVE, EXECUTABLE, MACRO, unsafe_path  # noqa: E402

import py7zr  # noqa: E402


def main() -> int:
    path, out = Path(sys.argv[1]), Path(sys.argv[2])
    flags, kinds, folders, total, entries = [], Counter(), Counter(), 0, 0
    with py7zr.SevenZipFile(path, "r") as z:
        encrypted = z.needs_password()
        for info in z.list():
            entries += 1
            if info.is_directory:
                continue
            name = info.filename
            total += info.uncompressed or 0
            parts = PurePosixPath(name.replace("\\", "/")).parts
            folders["/".join(parts[:2]) if len(parts) > 2 else (parts[0] if parts else "")] += 1
            ext = PurePosixPath(name).suffix.lower()
            kinds[ext or "(none)"] += 1
            reasons = []
            why = unsafe_path(name)
            if why:
                reasons.append(why)
            if getattr(info, "is_symlink", False):
                reasons.append("symlink")
            if ext in EXECUTABLE:
                reasons.append(f"executable/script type {ext}")
            if ext in MACRO:
                reasons.append(f"macro document {ext}")
            if ext in ARCHIVE:
                reasons.append(f"nested archive {ext}")
            if reasons:
                flags.append({"path": name, "size": info.uncompressed, "reasons": reasons})
    report = {"archive": str(path), "encrypted": encrypted, "entries": entries, "uncompressed_bytes": total,
              "fits_on_disk": total * 1.1 < shutil.disk_usage(path.parent).free, "top_folders": dict(folders.most_common()),
              "extensions": dict(kinds.most_common()), "flagged": flags, "flagged_count": len(flags)}
    out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("encrypted", "entries", "uncompressed_bytes", "flagged_count")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
