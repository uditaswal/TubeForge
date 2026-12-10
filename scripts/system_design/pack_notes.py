#!/usr/bin/env python3
"""Package the System Design study notes and examples as a deterministic ZIP."""
import argparse
from pathlib import Path
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZipInfo

NOTES_ROOT = Path(__file__).resolve().parents[2] / "docs" / "system-design-notes"


def pack_notes(output: Path) -> None:
    files = sorted(
        [*NOTES_ROOT.glob("*.md"), *NOTES_ROOT.glob("code/*.py")],
        key=lambda path: path.relative_to(NOTES_ROOT).as_posix(),
    )
    if not files:
        raise FileNotFoundError(f"No study notes found in {NOTES_ROOT}")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(dir=output.parent, delete=False) as pending:
            temporary = Path(pending.name)
            with ZipFile(pending, "w") as archive:
                for path in files:
                    member = ZipInfo(path.relative_to(NOTES_ROOT).as_posix())
                    member.create_system = 3  # Unix permissions, independent of the host.
                    member.external_attr = 0o100644 << 16
                    archive.writestr(member, path.read_bytes())
        temporary.replace(output)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="destination ZIP")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".zip":
        parser.error("output must end in .zip")
    pack_notes(args.output)


if __name__ == "__main__":
    main()
