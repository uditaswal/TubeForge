"""On/off switch for vidIQ use. Standard library only: the Claude hook loads this file by path.

Every checkout (git worktree) of the repository keeps ``data/vidiq/switch.json``. A change is written to
all of them and the newest one wins, so one command holds everywhere. A file that cannot be read means off.
"""

from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELATIVE = Path("data") / "vidiq" / "switch.json"

# The only vidIQ tools an agent may call while the switch is on: research, writing and scoring.
ALLOWED_TOOLS = frozenset("vidiq_" + name for name in (
    "balance", "credit_usage_list", "keyword_research", "outliers", "trending_videos", "trend_categories",
    "youtube_search", "get_videos_by_ids", "video_stats", "video_comments", "comment_insights", "video_transcript",
    "channel_stats", "channel_videos", "similar_thumbnails", "get_images", "upload_image", "score_title",
    "score_thumbnail", "generate_titles", "before_titles_thumbnails_and_ideas", "before_scripts_outlines_and_edits",
    "before_stating_script_length",
))


def switch_paths(root: Path = ROOT) -> list[Path]:
    override = os.environ.get("TUBEFORGE_VIDIQ_SWITCH")
    if override:
        return [Path(override)]
    roots = [root]
    try:
        listing = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"],
                                 capture_output=True, text=True, timeout=5, check=True).stdout
        roots += [Path(line[9:]) for line in listing.splitlines() if line.startswith("worktree ")]
    except (OSError, subprocess.SubprocessError):
        pass  # no git (containers): this checkout's own file is the only one
    return list(dict.fromkeys(path / RELATIVE for path in roots if path.is_dir()))


def status(paths: list[Path] | None = None) -> dict[str, object]:
    """Return ``enabled``, ``changed_at`` and ``changed_by``; on by default when never set."""
    newest: tuple[datetime, dict[str, object]] | None = None
    for path in paths or switch_paths():
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
            stamp = datetime.fromisoformat(state["changed_at"])
            if type(state["enabled"]) is not bool or stamp.utcoffset() is None:
                raise ValueError("invalid switch file")
        except FileNotFoundError:
            continue
        except (OSError, ValueError, KeyError, TypeError):
            return {"enabled": False, "changed_at": None, "changed_by": None, "error": f"unreadable {path}"}
        if newest is None or stamp > newest[0]:
            newest = (stamp, state)
    return newest[1] if newest else {"enabled": True, "changed_at": None, "changed_by": None}


def set_enabled(enabled: bool, *, actor: str, paths: list[Path] | None = None) -> dict[str, object]:
    state = {"enabled": enabled, "changed_at": datetime.now(UTC).isoformat(), "changed_by": actor}
    for path in paths or switch_paths():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        temporary.write_text(json.dumps(state) + "\n", encoding="utf-8")
        os.replace(temporary, path)
    return state


def refusal(tool_name: str, paths: list[Path] | None = None) -> str | None:
    """Why an agent may not call ``tool_name``, or None when this switch has no objection."""
    if "vidiq" not in tool_name.lower():
        return None
    if not status(paths)["enabled"]:
        return ("vidIQ is disabled by the operator. Do not call any vidIQ tool until they ask to enable it "
                "(scripts/publish_cli.py vidiq on).")
    if tool_name.rsplit("__", 1)[-1] not in ALLOWED_TOOLS:
        return "TubeForge allows vidIQ for research, writing and scoring only; this tool is not on that list."
    return None
