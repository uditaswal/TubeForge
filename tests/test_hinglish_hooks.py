"""Light checks for the Hinglish first-sentence lint and its worked example."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents" / "skills" / "hinglish-viral-script"
GUIDE = ROOT / "docs" / "viral-hinglish-style.md"


def embedded_file(name: str) -> str:
    block = GUIDE.read_text(encoding="utf-8").split(f"<!-- BEGIN {name} -->\n", 1)[1]
    return block.split("\n```\n", 1)[0].split("\n", 1)[1]


def load_lint():
    path = SKILL / "hook_lint.py"
    if path.is_file():
        return runpy.run_path(str(path))["lint_hook"]
    # The T3 worktree mounts .agents read-only. Exercise the exact file contents
    # supplied in the guide until they can be installed at the canonical path.
    namespace = {}
    exec(compile(embedded_file(path.name), str(GUIDE), "exec"), namespace)
    return namespace["lint_hook"]


lint_hook = load_lint()


class HinglishHookTest(unittest.TestCase):
    def test_flags_generic_openers_with_case_spacing_and_punctuation(self):
        for hook in (
            "Kya aap jaante hain?",
            "  ‘KYA, AAP JAANTE HAIN…’",
            "Toh, kya tumhe pata hai?",
            "Kya aapko maloom hai?",
            "क्या आप जानते हैं?",
            "Did you know the Gita discusses action?",
            "Aaj hum karma ki baat karenge.",
            "Namaste dosto!",
        ):
            with self.subTest(hook=hook):
                self.assertEqual(["generic-opening"], [issue.split(":")[0] for issue in lint_hook(hook)])

    def test_allows_concrete_questions_and_noninitial_phrase(self):
        for hook in (
            "Kya Arjun apna kartavya taal sakte the?",
            "Gita ka shlok yaad hai, par kya aap jaante hain uska aakhri hissa?",
            "Rank ka wait tumhari prep kha raha hai.",
        ):
            with self.subTest(hook=hook):
                self.assertEqual([], lint_hook(hook))

    def test_flags_empty_or_punctuation_only_sentence(self):
        for hook in ("   ", "“...?”"):
            with self.subTest(hook=hook):
                self.assertTrue(lint_hook(hook)[0].startswith("empty-hook:"))

    def test_enforces_eighteen_word_cap(self):
        hook = "Marks ka stress tumhari prep kha raha hai aur Gita ka ek shlok is par raasta dikhata hai"
        self.assertEqual(18, len(hook.split()))
        self.assertEqual([], lint_hook(hook))
        self.assertEqual(["hook-length: use at most 18 words (found 19)"], lint_hook(hook + " aaj"))

    def test_cli_reports_failure_on_stderr(self):
        path = SKILL / "hook_lint.py"
        entrypoint = [str(path)] if path.is_file() else ["-c", embedded_file(path.name)]
        result = subprocess.run(
            [sys.executable, "-B", *entrypoint, "Kya aap jaante hain?"],
            check=False, capture_output=True, text=True,
        )
        self.assertEqual(1, result.returncode)
        self.assertIn("generic-opening:", result.stderr)
        self.assertEqual("", result.stdout)

    def test_example_hook_is_lint_clean_and_matches_the_visible_opening(self):
        path = SKILL / "mahabharata-example.json"
        raw = path.read_text(encoding="utf-8") if path.is_file() else embedded_file(path.name)
        package = json.loads(raw)
        hook = package["script_sections"][0]["narration"]
        self.assertIn(hook, package["hook_options"])
        self.assertEqual(hook, package["scene_plans"][0]["on_screen_text"])
        self.assertEqual([], lint_hook(hook))
