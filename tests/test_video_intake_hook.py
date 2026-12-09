import io
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "hooks"))

import video_intake as hook  # noqa: E402


def run(prompt: str) -> dict | None:
    out = io.StringIO()
    hook.main(io.StringIO(json.dumps({"prompt": prompt})), out)
    return json.loads(out.getvalue()) if out.getvalue() else None


def test_generation_requests_trigger_the_questionnaire():
    for prompt in ("make a video from https://youtu.be/abc about Redis caching",
                   "generate a short for this idea: why TCP needs a handshake",
                   "https://example.com/post turn this into a long-form video",
                   "is video bana do iska https://youtu.be/xyz"):
        result = run(prompt)
        assert result, prompt
        context = result["hookSpecificOutput"]["additionalContext"]
        assert result["hookSpecificOutput"]["hookEventName"] == "UserPromptSubmit"
        assert "VIDEO INTAKE" in context and prompt.split()[0] in context or prompt[:20] in context


def test_other_messages_pass_through_silently():
    for prompt in ("", "/goal do something", "fix the bug in the publisher", "what does the worker do?", "skip intake make a video of x",
                   "go", "intake: go. make a video of x", "merge dev into main"):
        assert run(prompt) is None, prompt


def test_defaults_are_filled_and_input_is_included():
    context = run("create a video from https://youtu.be/abc: explain Kafka partitions")["hookSpecificOutput"]["additionalContext"]
    assert "https://youtu.be/abc" in context and "explain Kafka partitions" in context
    for label in ("SRT captions file: YES", "Thumbnail: YES", "Carousel post", "Short video (60-90 s): YES", "Long video: YES",
                  "Template / look: auto", "Background song: auto", "Upload / publish: NO"):
        assert label in context, label
    assert "Google Chirp 3 HD" in context


def test_operator_can_switch_items_off_in_the_message():
    context = run("make a video of x, no srt and without carousel, only short")["hookSpecificOutput"]["additionalContext"]
    assert "SRT captions file: NO (you said so" in context
    assert "Carousel post (YouTube, X, Instagram, Threads, Facebook): NO (you said so" in context
    assert "Long video: NO (you said so" in context
    assert "Thumbnail: YES" in context


def test_broken_config_or_input_never_blocks(tmp_path, monkeypatch):
    monkeypatch.setattr(hook, "CONFIG", tmp_path / "missing.json")
    monkeypatch.setattr(hook, "load_questions", lambda path=hook.CONFIG: hook.json.loads((tmp_path / "missing.json").read_text()))
    assert run("make a video of x") is None
    out = io.StringIO()
    assert hook.main(io.StringIO("not json"), out) == 0 and out.getvalue() == ""


def test_config_questions_are_valid():
    questions = hook.load_questions()
    ids = [q["id"] for q in questions]
    assert len(ids) == len(set(ids))
    for needed in ("srt", "quiz", "thumbnail", "carousel", "short", "long", "template", "song"):
        assert needed in ids
    assert next(q for q in questions if q["id"] == "publish")["default"] == "no"
    assert all(q["default"] for q in questions)


def test_settings_registers_the_hook():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    command = settings["hooks"]["UserPromptSubmit"][0]["hooks"][0]["command"]
    assert "scripts/hooks/video_intake.py" in command
