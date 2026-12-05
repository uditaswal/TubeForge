"""Connection check for the Google (Chirp 3 HD) and ElevenLabs voice connectors. Costs nothing: it only lists voices, models and quota.

    python scripts/tts_check.py            # checks both providers whose key is set
    python scripts/tts_check.py --google   # Google only
    python scripts/tts_check.py --elevenlabs

Keys are read from GOOGLE_TTS_API_KEY and ELEVENLABS_API_KEY in the environment. A missing key is reported by name and that provider is
skipped; nothing is printed that contains a key. Exit status 0 only when every requested check passed.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.providers.voice import elevenlabs_tts as el  # noqa: E402
from tubeforge.providers.voice import google_tts as g  # noqa: E402

CHIRP_NAME = g.CHIRP_VOICE


def check_google() -> bool:
    print("Google Cloud Text-to-Speech (Chirp 3 HD)")
    if not os.environ.get(g.KEY_ENV, "").strip():
        print(f"  {g.KEY_ENV} is not set: Google check skipped. Add it to .env (never to this output) and run again.")
        return False
    client = g.GoogleTtsClient(g.default_root())
    try:
        voices = client.list_voices(g.CHIRP_LANGUAGE)
    except g.GoogleTtsError as error:
        print(f"  FAILED: {error}")
        return False
    names = [v["name"] for v in voices]
    found = CHIRP_NAME in names
    print(f"  {g.CHIRP_LANGUAGE} voices listed: {len(names)}")
    print(f"  {CHIRP_NAME}: {'listed' if found else 'NOT listed'}")
    chirp = [n for n in names if "Chirp3-HD" in n]
    if chirp:
        print(f"  other Chirp 3 HD voices listed: {', '.join(n for n in chirp if n != CHIRP_NAME)[:400] or 'none'}")
    return found


def check_elevenlabs() -> bool:
    print("ElevenLabs")
    if not os.environ.get(el.KEY_ENV, "").strip():
        print(f"  {el.KEY_ENV} is not set: ElevenLabs check skipped. Add it to .env (never to this output) and run again.")
        return False
    client = el.ElevenLabsClient(el.default_root())
    ok = True
    try:
        quota = client.user_quota()
        print(f"  characters: {quota['used']} used of {quota['limit']}, {quota['remaining']} remaining this period")
    except el.ElevenLabsError as error:
        print(f"  quota FAILED: {error}")
        ok = False
    try:
        voice_id = client.resolve_voice(el.DEFAULT_VOICE_NAME, use_env=False)
        print(f"  voice {el.DEFAULT_VOICE_NAME!r}: found, id {voice_id}")
    except el.ElevenLabsError as error:
        print(f"  voice FAILED: {error}")
        ok = False
    try:
        model_id = client.resolve_model(el.DEFAULT_MODEL_NAME, use_env=False)
        print(f"  model {el.DEFAULT_MODEL_NAME!r}: found, id {model_id}")
    except el.ElevenLabsError as error:
        print(f"  model FAILED: {error}")
        ok = False
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--google", action="store_true", help="check Google only")
    parser.add_argument("--elevenlabs", action="store_true", help="check ElevenLabs only")
    args = parser.parse_args()
    only_one = args.google or args.elevenlabs
    results = []
    if args.google or not only_one:
        results.append(check_google())
    if args.elevenlabs or not only_one:
        results.append(check_elevenlabs())
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
