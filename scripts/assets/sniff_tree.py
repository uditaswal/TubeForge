"""After extraction: check every file's real type against its extension, and move disguised or executable files to quarantine.

Usage: python -I scripts/assets/sniff_tree.py LIBRARY_ROOT REPORT.json

A file whose first bytes are an executable (Windows PE, ELF, Mach-O) or a "#!" script, or whose extension is an
executable/script type, is moved to LIBRARY_ROOT/_quarantine/<same relative path> with mode 0600 (never deleted).
Everything else stays. Executable permission bits are removed everywhere.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from scan_zip import EXECUTABLE, MACRO, magic  # noqa: E402

BAD = {"windows-executable", "elf-executable", "macho", "macho/java", "script"}


def main() -> int:
    root, out = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
    moved, checked = [], 0
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root)
        if path.is_symlink():
            target = root / "_quarantine" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            moved.append({"path": str(rel), "reason": "symlink"})
            continue
        if not path.is_file() or rel.parts[0] == "_quarantine":
            continue
        checked += 1
        ext = path.suffix.lower()
        with open(path, "rb") as f:
            real = magic(f.read(16))
        reason = None
        if real in BAD:
            reason = f"content is {real} (extension {ext or 'none'})"
        elif ext in EXECUTABLE or ext in MACRO:
            reason = f"executable/script/macro type {ext}"
        if reason:
            target = root / "_quarantine" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(path, target)
            os.chmod(target, 0o600)
            moved.append({"path": str(rel), "reason": reason})
        elif path.stat().st_mode & 0o111:
            os.chmod(path, 0o644)
    out.write_text(json.dumps({"checked": checked, "quarantined": moved}, indent=1), encoding="utf-8")
    print(json.dumps({"checked": checked, "quarantined": len(moved)}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
