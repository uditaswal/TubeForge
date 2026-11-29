#!/usr/bin/env python3
"""T11: ask the Claude host runner for one kahani plan (one live call, operator-approved 29 Nov 2026) and save it for review.

    PYTHONPATH=src python scripts/kahani_live_t11.py --socket <runner.sock> --sources sources.json --out dir

Uses Codex's KahaniHostClient (durable two-attempt cache in a throwaway SQLite file). It never renders and never approves anything.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tubeforge.core.config import CodexProviderConfig, DatabaseConfig  # noqa: E402
from tubeforge.db.models import Base  # noqa: E402
from tubeforge.db.repositories import GenerationCacheRepository  # noqa: E402
from tubeforge.db.session import create_database  # noqa: E402
from tubeforge.domain.contracts import ContentRequest, SourceReference  # noqa: E402
from tubeforge.providers.content.factory import ClaudeHostRunnerContentProvider  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--socket", type=Path, required=True)
    parser.add_argument("--sources", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    sources = tuple(SourceReference(source_id=s["source_id"], url=s["url"], title=s["title"], excerpt=s["excerpt"])
                    for s in json.loads(args.sources.read_text(encoding="utf-8")))
    request = ContentRequest(
        topic="Hanuman ji aur Sanjeevani parvat", angle="Hanuman ji ne poora parvat hi kyun utha liya? (Valmiki Ramayana, Yuddha Kanda 74)",
        target_duration_seconds=50, language="hi", aspect_ratio="9:16", audience="general", prompt_version="m6-content-kahani-v1",
        voice_id="hf_beta", script_owner="claude", sources=sources)
    db = create_database(DatabaseConfig(url=f"sqlite:///{args.out / 'cache.db'}"))
    Base.metadata.create_all(db.engine)
    provider = ClaudeHostRunnerContentProvider(CodexProviderConfig(socket_path=args.socket, socket_timeout_seconds=590, timeout_seconds=900),
                                               GenerationCacheRepository(db.session_factory))
    try:
        plan = provider.generate_kahani(request, verified_sources_required=True, next_part_queued=False)
    finally:
        (args.out / "usage.json").write_text(json.dumps({"usage": provider.last_usage, "provenance": provider.last_provenance}, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    (args.out / "plan.json").write_text(json.dumps(plan.model_dump(mode="json"), ensure_ascii=False, indent=2), encoding="utf-8")
    print("plan saved:", args.out / "plan.json", "| usage:", provider.last_usage)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
