import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tubeforge import vidiq_switch

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = "mcp__abc__vidiq_keyword_research"


def run(script, *args, switch, stdin=""):
    env = {**os.environ, "TUBEFORGE_VIDIQ_SWITCH": str(switch)}
    return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *args], input=stdin, env=env,
                          capture_output=True, text=True, timeout=30)


def hook(switch, tool):
    result = run("hooks/vidiq_guard.py", switch=switch, stdin=json.dumps({"tool_name": tool}))
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)["hookSpecificOutput"]["permissionDecision"] if result.stdout else "pass"


def test_off_holds_in_new_processes_until_enabled(tmp_path):
    switch = tmp_path / "switch.json"
    assert hook(switch, RESEARCH) == "pass"
    assert run("publish_cli.py", "vidiq", "off", switch=switch).returncode == 0
    for tool in (RESEARCH, "mcp__abc__vidiq_balance", "mcp__plugin_vidiq_vidiq__vidiq_outliers"):
        assert hook(switch, tool) == "deny"
    assert hook(switch, "Bash") == "pass"
    assert json.loads(run("publish_cli.py", "vidiq", "status", switch=switch).stdout)["enabled"] is False
    run("publish_cli.py", "vidiq", "on", switch=switch)
    assert hook(switch, RESEARCH) == "pass"


@pytest.mark.parametrize("name", ["social_post_publish", "update_video", "update_video_thumbnail", "reply_to_comment",
                                  "youtube_comment_remove", "connect_youtube_channel", "generate_video",
                                  "voiceover_generate", "daily_credits_claim"])
def test_publishing_and_paid_media_tools_are_refused_even_when_on(tmp_path, name):
    assert hook(tmp_path / "switch.json", f"mcp__abc__vidiq_{name}") == "deny"


def test_broken_file_means_off(tmp_path):
    switch = tmp_path / "switch.json"
    switch.write_text("{not json")
    assert hook(switch, RESEARCH) == "deny"


def test_hook_blocks_when_it_cannot_read_its_input(tmp_path):
    assert run("hooks/vidiq_guard.py", switch=tmp_path / "s.json", stdin="garbage").returncode == 2


def test_dry_run_writes_nothing(tmp_path):
    switch = tmp_path / "switch.json"
    assert run("publish_cli.py", "vidiq", "off", "--dry-run", switch=switch).returncode == 0
    assert not switch.exists()


def test_newest_checkout_wins(tmp_path):
    first, second = tmp_path / "a.json", tmp_path / "b.json"
    vidiq_switch.set_enabled(False, actor="t", paths=[first, second])
    vidiq_switch.set_enabled(True, actor="t", paths=[second])
    assert vidiq_switch.status([first, second])["enabled"] is True
