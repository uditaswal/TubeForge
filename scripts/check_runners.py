#!/usr/bin/env python3
"""Is each host writer runner on the same prompt as the worker? Uses the runners' no-cost preflight (no model call, no attempt used).

    PYTHONPATH=src python scripts/check_runners.py [--claude-socket data/run/claude/claude.sock] [--codex-socket /run/tubeforge-codex/codex.sock]

The worker refuses a runner whose ``prompt_sha256`` differs from its own, so after a prompt change a stale runner fails every plan. This prints, per runner, MATCH or STALE and
the command that fixes it (the Claude runner restarts with ``scripts/restart_stack.sh``; the Codex runner is root-owned: ``scripts/deploy_codex_runner.sh``). Exit 1 if any runner is stale.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.domain.contracts import ContentRequest, SourceReference, generation_request_content  # noqa: E402
from tubeforge.providers.content.host_runner import _request  # noqa: E402
from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest, encode_request  # noqa: E402
from tubeforge.providers.content.kahani_runner import prepare_kahani  # noqa: E402

FIX = {"claude": "scripts/restart_stack.sh --no-build  (restarts the Claude runner)",
       "codex": "scripts/restart_stack.sh --no-build for the user-level runner, or scripts/deploy_codex_runner.sh (sudo) for the root-owned system runner"}


def probe(owner: str) -> GenerateKahaniPlanRequest:
    request = ContentRequest(topic="runner check", angle="runner check", target_duration_seconds=50, language="hi", aspect_ratio="9:16", audience="general",
                             prompt_version="m6-content-kahani-v1", script_owner=owner,
                             sources=(SourceReference(source_id="s1", url="https://example.org/check", title="check", excerpt="runner check excerpt " * 12),))
    return GenerateKahaniPlanRequest(operation="PreflightKahaniPlanV1", request=generation_request_content(request))   # shaped exactly as the worker sends it


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--claude-socket", default="data/run/claude/claude.sock")
    parser.add_argument("--codex-socket", default=None, help="default: the user-level runner socket data/run/codex/codex.sock when it exists, else the system /run/tubeforge-codex/codex.sock")
    args = parser.parse_args()
    stale = False
    user_socket = Path("data/run/codex/codex.sock")
    args.codex_socket = args.codex_socket or str(user_socket if user_socket.exists() else "/run/tubeforge-codex/codex.sock")
    for owner, path in (("claude", args.claude_socket), ("codex", args.codex_socket)):
        message = probe(owner)
        mine = prepare_kahani(message, max_chars=200_000).prompt_sha256
        try:
            raw = _request(path, encode_request(message), 60)
            body = json.loads(raw)
            theirs = ((body.get("result") or {}).get("provenance") or {}).get("prompt_sha256")
            if theirs is None:
                print(f"{owner:7} REJECTED     {(body.get('failure') or {}).get('message', raw[:200])!s:.220}")
                stale = True
                continue
        except Exception as error:   # noqa: BLE001 - report, never crash a deploy check
            print(f"{owner:7} UNREACHABLE  {path}: {str(error)[:100]}")
            continue
        if theirs == mine:
            print(f"{owner:7} MATCH        prompt {mine[:12]}")
        else:
            stale = True
            print(f"{owner:7} STALE        runner {str(theirs)[:12]} != worker {mine[:12]}; fix: {FIX[owner]}")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
