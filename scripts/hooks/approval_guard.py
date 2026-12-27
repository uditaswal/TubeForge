#!/usr/bin/env python3
"""PreToolUse hook for Bash: the publishing approval belongs to the operator, never to an agent."""

from __future__ import annotations

import json
import re
import sys

APPROVE = re.compile(r"publish(?:ing)?_cli(?:\.py)?\b[^|;&\n]*\bapprove\b|/api/publishing/control/[^\s'\"]*approve")


def main() -> int:
    try:
        command = str(json.load(sys.stdin)["tool_input"]["command"])
    except Exception as error:  # fail closed
        print(f"approval guard failed, call refused: {type(error).__name__}", file=sys.stderr)
        return 2
    if APPROVE.search(command) and "--dry-run" not in command:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                          "permissionDecisionReason": "Only the operator approves a release. Do not run or simulate approve."}}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
