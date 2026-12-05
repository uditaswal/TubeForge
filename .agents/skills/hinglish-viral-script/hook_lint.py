#!/usr/bin/env python3
"""Flag filler openers and excess length in one spoken Roman Hinglish hook."""

import argparse
import re
import sys
import unicodedata

MAX_WORDS = 18
_WORD = re.compile(r"[^\W_]+(?:[’'-][^\W_]+)*")
_GENERIC_START = re.compile(
    r"^(?:(?:to+h?|so|guys) )?"
    r"(?:ky+a+ (?:(?:aap(?:ko)?|tum(?:he)?) )?"
    r"(?:ja+a?n(?:ate|te|ti)|pata|maloom)"
    r"|क्या (?:(?:आप(?:को)?|तुम(?:्हें)?) )?(?:जानते|जानती|पता|मालूम)"
    r"|did you know|do you know|have you ever wondered"
    r"|aaj (?:hum|ham|main) (?:(?:[^ ]+ ){1,6}(?:ki|par) )?(?:baat|batayenge|bataunga)"
    r"|namaste dosto|welcome back|hey guys)(?: |$)"
)


def lint_hook(hook: str) -> list[str]:
    """Return actionable messages for the first spoken sentence."""
    normalized = unicodedata.normalize("NFKC", hook).casefold()
    words = _WORD.findall(normalized)
    if not words:
        return ["empty-hook: supply the first spoken sentence"]

    opener = "".join(
        " " if unicodedata.category(char)[0] in {"P", "S"} else char
        for char in normalized
    )
    issues = []
    if _GENERIC_START.match(" ".join(opener.split())):
        issues.append("generic-opening: lead with a specific decision, consequence, or tension")
    if len(words) > MAX_WORDS:
        issues.append(f"hook-length: use at most {MAX_WORDS} words (found {len(words)})")
    return issues


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("hook", help="the first spoken sentence, without production notes")
    args = parser.parse_args()
    issues = lint_hook(args.hook)
    for issue in issues:
        print(issue, file=sys.stderr)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
