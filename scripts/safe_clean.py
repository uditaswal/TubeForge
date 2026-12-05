#!/usr/bin/env python3
"""Delete scratch files and folders, and nothing else.

Dry run by default: the script lists what it would delete and deletes nothing.
Add --yes to delete. Every path is checked before the first deletion; if any
path is refused, nothing is deleted and the exit code is 2.

    python3 scripts/safe_clean.py ~/tmp/old-render                  # dry run
    python3 scripts/safe_clean.py ~/tmp/old-render data/tmp/x --yes  # delete

Only paths inside a scratch root may be deleted:
    $HOME/tmp, <repo>/data/tmp, <repo>/data/scratch

A path is refused when:
  - it is not inside a scratch root, or it is a scratch root itself;
  - it is itself a symlink, or any folder between it and its scratch root is a
    symlink (a link is never followed);
  - its real path (os.path.realpath) is inside or equal to a protected root, or
    is a folder that contains one;
  - it is a folder containing a symlink anywhere in its tree.

Protected roots (irreplaceable or paid-for data, see docs/data-protection.md):
    data/proofs, data/cache, data/library, data/hosted, data/music,
    data/reference-reels, data/backups, data/*.db*

Exit codes: 0 done (or dry run listed), 1 deletion failed part way, 2 refused.
"""

from __future__ import annotations

import argparse
import fnmatch
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SCRATCH_RELATIVE = ("data/tmp", "data/scratch")
PROTECTED_RELATIVE = (
    "data/proofs",
    "data/cache",
    "data/library",
    "data/hosted",
    "data/music",
    "data/reference-reels",
    "data/backups",
)
PROTECTED_DB_PATTERN = "*.db*"  # directly under data/


@dataclass(frozen=True)
class Roots:
    """Where the repository and the home folder are; injectable for tests."""

    repo: Path
    home: Path

    @property
    def data_dir(self) -> Path:
        return self.repo / "data"

    def scratch_roots(self) -> list[Path]:
        return [self.home / "tmp"] + [self.repo / rel for rel in SCRATCH_RELATIVE]

    def protected_roots(self) -> list[Path]:
        return [self.repo / rel for rel in PROTECTED_RELATIVE]


def default_roots() -> Roots:
    home = os.environ.get("HOME") or os.path.expanduser("~")
    return Roots(repo=REPO_ROOT, home=Path(home))


def _real(path: str | Path) -> str:
    return os.path.realpath(str(path))


def _inside(child: str, parent: str) -> bool:
    """True when child is parent or lies below it (both already real paths)."""
    parent = parent.rstrip(os.sep)
    return child == parent or child.startswith(parent + os.sep)


def protected_reason(real: str, roots: Roots) -> str | None:
    """Reason why a real path is protected, or None."""
    for root in roots.protected_roots():
        if _inside(real, _real(root)):
            return f"inside protected root {root.relative_to(roots.repo)}"
    data_real = _real(roots.data_dir)
    if os.path.dirname(real) == data_real and fnmatch.fnmatch(
        os.path.basename(real), PROTECTED_DB_PATTERN
    ):
        return "database file under data/ (data/*.db*)"
    return None


def contains_protected(real: str, roots: Roots) -> str | None:
    """Reason why a folder would contain a protected root, or None."""
    for root in roots.protected_roots():
        if _inside(_real(root), real):
            return f"contains protected root {root.relative_to(roots.repo)}"
    return None


def scratch_reason(path_abs: str, roots: Roots) -> str | None:
    """Check that a lexical absolute path sits in a scratch root without symlinks.

    The root may be named through a symlink (for example tubeforge-dev/data/tmp
    through data -> ../Youtube_Video_Producer/data); the walk from the path up
    to the root must contain no symlink, and the real path must stay inside the
    real path of that same root.
    """
    matched_any_root = False
    for root in roots.scratch_roots():
        for root_name in {os.path.abspath(str(root)), _real(root)}:
            if path_abs == root_name:
                return "is a scratch root itself; delete its contents instead"
            if not path_abs.startswith(root_name + os.sep):
                continue
            matched_any_root = True
            current = root_name
            for part in os.path.relpath(path_abs, root_name).split(os.sep):
                current = os.path.join(current, part)
                if os.path.islink(current):
                    return f"reached through a symlink: {current}"
            if _inside(_real(path_abs), _real(root)):
                return None
            return "real path resolves outside its scratch root"
    if matched_any_root:
        return "not inside a scratch root"
    allowed = ", ".join(str(r) for r in roots.scratch_roots())
    return f"not inside an allowed scratch root ({allowed})"


@dataclass
class Target:
    path: str
    kind: str  # "file" or "dir"
    entries: int
    size: int


def check_target(raw: str, roots: Roots) -> tuple[Target | None, str | None]:
    """Return (target, None) when deletable, or (None, reason) when refused."""
    path_abs = os.path.abspath(raw)
    if os.path.islink(path_abs):
        return None, "is a symlink; links are never followed or deleted"
    if not os.path.exists(path_abs):
        return None, "does not exist"

    reason = scratch_reason(path_abs, roots)
    if reason:
        return None, reason

    real = _real(path_abs)
    reason = protected_reason(real, roots) or contains_protected(real, roots)
    if reason:
        return None, reason

    if os.path.isdir(path_abs):
        entries = 0
        size = 0
        for dirpath, dirnames, filenames in os.walk(path_abs, followlinks=False):
            for name in dirnames + filenames:
                full = os.path.join(dirpath, name)
                if os.path.islink(full):
                    return None, f"contains a symlink, refusing the whole folder: {full}"
                entry_real = _real(full)
                reason = protected_reason(entry_real, roots)
                if reason:
                    return None, f"contains {full} which is {reason}"
                entries += 1
            for name in filenames:
                try:
                    size += os.path.getsize(os.path.join(dirpath, name))
                except OSError:
                    pass
        return Target(path_abs, "dir", entries, size), None

    try:
        size = os.path.getsize(path_abs)
    except OSError:
        size = 0
    return Target(path_abs, "file", 1, size), None


def _human(size: int) -> str:
    value = float(size)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if value < 1024 or unit == "GiB":
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} GiB"


def main(argv: list[str] | None = None, roots: Roots | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Delete scratch paths (dry run unless --yes). Protected data is refused."
    )
    parser.add_argument("paths", nargs="+", help="files or folders to delete")
    parser.add_argument("--yes", action="store_true", help="actually delete (default: dry run)")
    args = parser.parse_args(argv)
    roots = roots or default_roots()

    targets: list[Target] = []
    refusals: list[str] = []
    for raw in args.paths:
        target, reason = check_target(raw, roots)
        if reason is not None:
            refusals.append(f"REFUSED {raw}: {reason}")
        elif target is not None:
            targets.append(target)

    if refusals:
        for line in refusals:
            print(line, file=sys.stderr)
        print("Nothing deleted: fix or remove the refused paths and run again.", file=sys.stderr)
        return 2

    for target in targets:
        print(f"{target.kind:4} {target.path} ({target.entries} item(s), {_human(target.size)})")

    if not args.yes:
        print(f"DRY RUN: {len(targets)} path(s) listed, nothing deleted. Re-run with --yes to delete.")
        return 0

    for target in targets:
        try:
            if target.kind == "dir":
                shutil.rmtree(target.path)
            else:
                os.remove(target.path)
        except OSError as exc:
            print(f"FAILED {target.path}: {exc}", file=sys.stderr)
            return 1
        print(f"deleted {target.path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
