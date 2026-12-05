"""Narration lines through a cached connector: Google Chirp 3 HD or ElevenLabs. Modelled on scripts/viral_proof/chirp3_lines.py.

    python scripts/tts_lines.py --provider google --script script.json --out DIR [--voice hi-IN-Chirp3-HD-Enceladus] [--lines 1 2 3]
    python scripts/tts_lines.py --provider elevenlabs --script script.json --out DIR [--voice Viraj] [--model "Eleven v4"] [--lines 1 2 3]

script.json is {"lines": ["...", "..."]} (a bare list of strings also works). Each selected line is synthesized through the provider's cache:
a line already cached makes no call and is not counted. Output: DIR/lineN.wav and DIR/lineN.json (metadata, no key). Stops at the first refusal,
keeping what was written before it. Keys come from GOOGLE_TTS_API_KEY or ELEVENLABS_API_KEY in the environment only.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from tubeforge.providers.voice import elevenlabs_tts as el  # noqa: E402
from tubeforge.providers.voice import google_tts as g  # noqa: E402


def load_lines(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    lines = data["lines"] if isinstance(data, dict) else data
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise SystemExit(f"{path}: expected {{\"lines\": [\"...\"]}} or a list of strings.")
    return lines


def synthesize(provider: str, text: str, args: argparse.Namespace):
    if provider == "google":
        client = g.GoogleTtsClient(g.default_root())
        voice = args.voice or g.CHIRP_VOICE
        result = client.synthesize_chirp(text, voice=voice, language_code=g.CHIRP_LANGUAGE)
        return result, {"provider": "google-cloud-tts", "model": "chirp3-hd", "voice": voice, "language": g.CHIRP_LANGUAGE}
    client = el.ElevenLabsClient(el.default_root())
    voice = args.voice or el.DEFAULT_VOICE_NAME
    model = args.model or el.DEFAULT_MODEL_NAME
    result = client.synthesize(text, voice_name=voice, model_name=model, language_code=el.DEFAULT_LANGUAGE)
    return result, {"provider": "elevenlabs", "model": model, "voice": voice, "language": el.DEFAULT_LANGUAGE}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--provider", required=True, choices=["google", "elevenlabs"])
    parser.add_argument("--script", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--voice", help="Chirp voice name (google) or ElevenLabs voice name (default Viraj)")
    parser.add_argument("--model", help="ElevenLabs model name (default Eleven v4); ignored for google")
    parser.add_argument("--lines", nargs="*", type=int, help="1-based line numbers (default: every line)")
    args = parser.parse_args()

    lines = load_lines(args.script)
    wanted = args.lines or list(range(1, len(lines) + 1))
    bad = [n for n in wanted if not 1 <= n <= len(lines)]
    if bad:
        raise SystemExit(f"Line numbers out of range (1-{len(lines)}): {bad}")
    args.out.mkdir(parents=True, exist_ok=True)

    for number in wanted:
        text = lines[number - 1]
        try:
            result, info = synthesize(args.provider, text, args)
        except (g.GoogleTtsError, el.ElevenLabsError) as error:
            print(f"line {number}: stopped: {error}")
            return 1
        seconds = round(_wav_seconds(result.wav), 2)
        (args.out / f"line{number}.wav").write_bytes(result.wav)
        meta = {**info, "text": text, "characters": len(text), "billed_characters": result.characters, "seconds": seconds,
                "from_cache": result.cached}
        (args.out / f"line{number}.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        state = "from cache (no call)" if result.cached else f"provider call OK, {result.characters} characters billed"
        print(f"line {number}: {state}, {seconds}s")
    return 0


def _wav_seconds(wav: bytes) -> float:
    import io
    import wave

    with wave.open(io.BytesIO(wav), "rb") as source:
        return source.getnframes() / source.getframerate()


if __name__ == "__main__":
    raise SystemExit(main())
