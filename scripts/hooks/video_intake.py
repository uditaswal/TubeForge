#!/usr/bin/env python3
"""Claude Code UserPromptSubmit hook: video-generation intake questionnaire.

When the operator's message looks like a request to make a video (a verb like make/generate/create plus a video word, or a link
together with a video word), this hook adds context telling Claude to answer FIRST with a pre-filled questionnaire (defaults from
config/video-intake/questions.json, mostly 'yes') that includes the input the operator gave, and to wait for 'go' or edits before
doing any work. It never blocks the prompt and never calls the network. Messages that start with '/', say 'skip intake', or
confirm an intake ('intake: go') pass through untouched. Standard library only. Guide: docs/video-intake.md
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "config" / "video-intake" / "questions.json"
URL = re.compile(r"https?://[^\s<>\")']+", re.I)
VERBS = re.compile(r"\b(generate|make|create|produce|render|build|turn|convert|clip|cut|banao|bana|banado|banana)\b", re.I)
VIDEO_WORDS = re.compile(r"\b(video|videos|short|shorts|reel|reels|clip|clips|documentary|episode|explainer|long[- ]?form|film)\b", re.I)
SKIP = re.compile(r"(skip (the )?(intake|questionnaire|questions)|no questions|intake\s*:\s*(go|confirmed)|^\s*(go|yes|ok|okay|proceed)\s*[.!]?\s*$)", re.I)
MAX_INPUT = 1500


def load_questions(path: Path = CONFIG) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))["questions"]


def wants_video(prompt: str) -> bool:
    """True when the message reads like 'make a video from this'. Deliberately generous: Claude is told to ignore the reminder if it is wrong."""
    text = prompt.strip()
    if not text or text.startswith("/") or SKIP.search(text):
        return False
    has_url = bool(URL.search(text))
    has_video_word = bool(VIDEO_WORDS.search(text))
    has_verb = bool(VERBS.search(text))
    if has_verb and has_video_word:
        return True
    return has_url and has_video_word


def operator_overrides(prompt: str, questions: list[dict]) -> dict[str, str]:
    """'no srt', 'without carousel', 'skip quiz' in the message switch that item off; 'only short' keeps just that format."""
    lowered = prompt.lower()
    found: dict[str, str] = {}
    for q in questions:
        words = "|".join(re.escape(k) for k in q.get("keywords", []))
        if words and re.search(rf"\b(no|without|skip|don'?t (need|want)|not need)\s+(an?\s+|the\s+)?({words})\b", lowered):
            found[q["id"]] = "no"
    if re.search(r"\b(only|just)\s+(a\s+)?(short|shorts|reel)\b", lowered):
        found.setdefault("long", "no")
    if re.search(r"\b(only|just)\s+(a\s+)?(long[- ]?form|long video)\b", lowered):
        found.setdefault("short", "no")
    return found


def summarise_input(prompt: str) -> dict:
    urls = list(dict.fromkeys(URL.findall(prompt)))
    text = prompt.strip()
    return {"links": urls, "text": text[:MAX_INPUT] + ("..." if len(text) > MAX_INPUT else "")}


def build_context(prompt: str, questions: list[dict] | None = None) -> str:
    questions = questions or load_questions()
    overrides = operator_overrides(prompt, questions)
    given = summarise_input(prompt)
    rows = []
    for q in questions:
        answer = overrides.get(q["id"], q["default"])
        shown = {"yes": "YES", "no": "NO"}.get(answer, answer)
        suffix = " (you said so in your message)" if q["id"] in overrides else ""
        rows.append(f"- {q['label']}: {shown}{suffix}. {q['detail']}")
    links = "\n".join(f"  - {u}" for u in given["links"]) or "  - none"
    return (
        "VIDEO INTAKE (project hook). The operator's message looks like a request to generate a video.\n"
        "UNLESS this is clearly not a request for a NEW video (a fix, a question, code, or work on an existing video): before any "
        "work, tools or plans, reply with the questionnaire below, filled in exactly as shown (change an answer only if the message "
        "contradicts it, and write N/A for items that do not apply, such as quiz or end screen on a Short). Show the captured input, "
        "then ask the operator to reply 'go' to accept or to edit any line. State the paid steps and their cost first "
        "(Google Chirp characters, Codex picture calls, writer calls) as AGENTS.md requires. Do nothing else until they answer. "
        "After they answer, do not ask again for the same request; carry the confirmed answers into the plan and the spec.\n\n"
        "Input captured from the message:\n"
        f"  Links:\n{links}\n"
        f"  Brief / idea / pasted text:\n  \"\"\"\n  {given['text']}\n  \"\"\"\n\n"
        "Questionnaire (pre-filled defaults):\n" + "\n".join(rows) + "\n\n"
        "Rules that stay on: nothing is published or uploaded without a separate approval; facts only from the supplied or checked "
        "sources; look at the real frames before calling a video done. The operator can say 'skip intake' to bypass this."
    )


def main(stdin=None, stdout=None) -> int:
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    try:
        payload = json.loads(stdin.read() or "{}")
    except ValueError:
        return 0
    prompt = str(payload.get("prompt") or "")
    try:
        if not wants_video(prompt):
            return 0
        context = build_context(prompt)
    except (OSError, ValueError, KeyError):
        return 0   # a broken config must never block the operator's prompt
    json.dump({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}, stdout)
    return 0


if __name__ == "__main__":
    sys.exit(main())
