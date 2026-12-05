"""Hindi Chirp 3 HD narration lines through Google Cloud Text-to-Speech (v1 REST), cached by content hash.

    GOOGLE_TTS_API_KEY=... python chirp3_lines.py <script.json> <cache dir> <out dir> <voice> <line numbers...>

Each line is requested only if its (voice, rate, text) hash is not already in the cache; every cached line keeps a JSON sidecar with its
metadata. The key is read from the environment, sent only in the x-goog-api-key header, and never printed. Stops at the first refusal.
"""
from __future__ import annotations

import base64, hashlib, json, os, sys, urllib.error, urllib.request, wave
from datetime import UTC, datetime
from pathlib import Path

URL = "https://texttospeech.googleapis.com/v1/text:synthesize"


def main() -> None:
    script, cache, out, voice = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4]
    wanted = [int(n) for n in sys.argv[5:]]
    key = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
    lines = json.loads(script.read_text(encoding="utf-8"))["lines"]
    for folder in (cache, out):
        folder.mkdir(parents=True, exist_ok=True)
    for number in wanted:
        text, rate = lines[number - 1], 1.0
        k = hashlib.sha256(json.dumps({"api": "texttospeech.v1", "voice": voice, "rate": rate, "text": text}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
        wav, meta = cache / f"{k}.wav", cache / f"{k}.json"
        if wav.is_file() and meta.is_file():
            print(f"line {number}: from cache (no call)")
        else:
            if not key:
                raise SystemExit("GOOGLE_TTS_API_KEY is not set and this line is not cached.")
            body = json.dumps({"input": {"text": text}, "voice": {"languageCode": "hi-IN", "name": voice},
                               "audioConfig": {"audioEncoding": "LINEAR16", "speakingRate": rate}}, ensure_ascii=False).encode()
            request = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json; charset=utf-8", "x-goog-api-key": key})
            try:
                with urllib.request.urlopen(request, timeout=60) as response:   # noqa: S310 - fixed https endpoint above
                    audio = base64.b64decode(json.loads(response.read())["audioContent"])
            except urllib.error.HTTPError as error:
                raise SystemExit(f"line {number}: Google refused the request: HTTP {error.code} {error.read().decode('utf-8', 'replace')[:300]}")
            wav.write_bytes(audio)
            with wave.open(str(wav)) as w:
                seconds = round(w.getnframes() / w.getframerate(), 2)
            meta.write_text(json.dumps({"text": text, "api": "Cloud Text-to-Speech v1 text:synthesize", "voice": voice, "language": "hi-IN", "speaking_rate": rate,
                                        "characters": len(text), "seconds": seconds, "created": datetime.now(UTC).isoformat(timespec="seconds")},
                                       ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"line {number}: Google call OK, {seconds}s, {len(text)} characters")
        for suffix in (".wav", ".json"):
            (out / f"line{number}{suffix}").write_bytes((cache / f"{k}{suffix}").read_bytes())


if __name__ == "__main__":
    main()
