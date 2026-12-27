#!/usr/bin/env python3
"""TubeForge publishing commands.

``publish_cli.py vidiq on|off|status`` runs here. Everything else (status, defaults, prepare, upload-unlisted,
set-schedule, approve, cancel, extras, playlist, quizzes-entered) runs inside the web container; see ``--help``.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge import vidiq_switch  # noqa: E402


def in_container(argv: list[str]) -> int:
    """Hand the command to the web container, which holds the database and keys."""
    root = Path(__file__).resolve().parents[1]
    args = [value.replace(str(root), "/app") for value in argv]
    tty = [] if sys.stdin.isatty() and sys.stdout.isatty() else ["-T"]
    os.chdir(root)
    os.execvp("docker", ["docker", "compose", "exec", *tty, "web", "python", "-m", "tubeforge.publishing_cli", *args])


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] != "vidiq":
        return in_container(argv)
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    vidiq = commands.add_parser("vidiq", help="turn vidIQ use on or off for all later videos")
    vidiq.add_argument("action", choices=("on", "off", "status"))
    vidiq.add_argument("--dry-run", action="store_true", help="print the change without writing it")
    args = parser.parse_args(argv)
    if args.action == "status":
        print(json.dumps(vidiq_switch.status()))
        return 0
    enabled = args.action == "on"
    if args.dry_run:
        print(json.dumps({"dry_run": True, "enabled": enabled, "files": [str(p) for p in vidiq_switch.switch_paths()]}))
        return 0
    print(json.dumps(vidiq_switch.set_enabled(enabled, actor=getpass.getuser())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
