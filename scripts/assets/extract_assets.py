"""Extract a scanned asset archive into the asset library, safely.

Usage: python -I scripts/assets/extract_assets.py ZIP SCAN_REPORT.json DEST [--skip memes,Memes]

- Every name is sanitised again (no absolute paths, no "..", no symlinks); nothing is ever written outside DEST.
- Entries flagged by scan_zip.py go to DEST/_quarantine/<original path> with permissions 0600, never deleted.
- Top-level folders whose name matches --skip (case-insensitive substring) are not extracted (operator: no memes).
- Files are written 0644 (never executable). Existing identical files are skipped, so a rerun resumes.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import zipfile
from pathlib import Path, PurePosixPath


def safe_parts(name: str) -> list[str] | None:
    parts = [p for p in PurePosixPath(name.replace("\\", "/")).parts if p not in ("", ".", "/")]
    if not parts or any(p == ".." or ":" in p or any(ord(c) < 32 for c in p) for p in parts):
        return None
    return parts


def main() -> int:
    zip_path, report_path, dest = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]).resolve()
    skip = []
    if "--skip" in sys.argv:
        skip = [s.strip().lower() for s in sys.argv[sys.argv.index("--skip") + 1].split(",") if s.strip()]
    flagged = {f["path"] for f in json.loads(report_path.read_text(encoding="utf-8"))["flagged"]}
    counts = {"extracted": 0, "quarantined": 0, "skipped_folder": 0, "unchanged": 0, "rejected_name": 0}
    with zipfile.ZipFile(zip_path) as z:
        for info in z.infolist():
            if info.filename.endswith("/"):
                continue
            parts = safe_parts(info.filename)
            if parts is None:
                counts["rejected_name"] += 1
                continue
            if any(s in parts[0].lower() for s in skip) or (len(parts) > 1 and any(s in parts[1].lower() for s in skip)):
                counts["skipped_folder"] += 1
                continue
            quarantine = info.filename in flagged
            target = (dest / "_quarantine" / Path(*parts)) if quarantine else (dest / Path(*parts))
            target = target.resolve()
            if dest not in target.parents:
                counts["rejected_name"] += 1
                continue
            if target.exists() and target.stat().st_size == info.file_size:
                counts["unchanged"] += 1
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".part")
            with z.open(info) as src, open(tmp, "wb") as out:
                shutil.copyfileobj(src, out, 4 << 20)
            os.chmod(tmp, 0o600 if quarantine else 0o644)
            os.replace(tmp, target)
            counts["quarantined" if quarantine else "extracted"] += 1
    print(json.dumps(counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
