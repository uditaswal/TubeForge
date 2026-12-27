#!/usr/bin/env python3
"""PreToolUse hook: refuse vidIQ tools while the switch is off, and any non-research vidIQ tool always."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path


def main() -> int:
    try:
        path = Path(__file__).resolve().parents[2] / "src" / "tubeforge" / "vidiq_switch.py"
        spec = importlib.util.spec_from_file_location("vidiq_switch", path)
        switch = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(switch)
        reason = switch.refusal(str(json.load(sys.stdin)["tool_name"]))
    except Exception as error:  # fail closed: exit code 2 blocks the call, any other code would let it run
        print(f"vidIQ guard failed, call refused: {type(error).__name__}", file=sys.stderr)
        return 2
    if reason:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": reason}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
