#!/usr/bin/env python3
"""Thin repository wrapper for ``tubeforge.video_cli`` (packaged inside src/tubeforge/video_cli.py)."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from tubeforge.video_cli import audit_video, build_parser, main, scaffold_episode, validate_episode  # noqa: E402, F401

if __name__ == "__main__":
    raise SystemExit(main())
