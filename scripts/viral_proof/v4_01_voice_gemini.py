"""v4 step 1: narration through Gemini TTS on the Agent Platform (Vertex) endpoint, one request per script line.

Every request is cached by a hash of (model, voice, style prompt, text): an identical line is never sent to Google twice, and each cached
line keeps a JSON sidecar with its metadata (text, model, voice, prompt, characters, tokens, seconds, date). Lines are joined with the
preset pauses into voice.npy / voice.json (the same files the Kokoro step wrote), so the audio and video steps are unchanged.

    GOOGLE_TTS_API_KEY=... python v4_01_voice_gemini.py <script.json> <work dir> [<cache dir>] [<voice lines dir>]

The key is read from the environment only and is never printed or written.
"""
from __future__ import annotations

import base64, hashlib, json, os, sys, time, urllib.error, urllib.request, wave
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, "src")
from tubeforge.media import speech

MODEL = "gemini-3.1-flash-tts-preview"
VOICE = "Puck"
PROMPT = ("Read the following Hindi script as an energetic, clear, and engaging narrator. Maintain crisp pronunciation, "
          "a confident upbeat pace, and natural inflection without sounding overly dramatic")
URL = f"https://aiplatform.googleapis.com/v1/publishers/google/models/{MODEL}:generateContent"
GAPS = [0.80, 0.40, 0.40, 0.45, 0.35, 0.55, 0.50, 0.0]   # longer pause after the hook question and the reveal (same as the Kokoro cut)


def cache_key(text: str) -> str:
    return hashlib.sha256(json.dumps({"model": MODEL, "voice": VOICE, "prompt": PROMPT, "text": text}, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def call_google(text: str, key: str) -> tuple[bytes, int, int]:
    body = json.dumps({"contents": [{"role": "user", "parts": [{"text": PROMPT + ":\n\n" + text}]}],
                       "generationConfig": {"responseModalities": ["AUDIO"], "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": VOICE}}}}},
                      ensure_ascii=False).encode()
    for attempt in range(3):
        request = urllib.request.Request(URL, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(request, timeout=120) as response:   # noqa: S310 - fixed https endpoint above
                data = json.loads(response.read())
            part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
            rate = 24000
            for token in str(part.get("mimeType", "")).split(";"):
                if token.strip().startswith("rate="):
                    rate = int(token.split("=")[1])
            return base64.b64decode(part["data"]), rate, int(data.get("usageMetadata", {}).get("totalTokenCount", 0))
        except urllib.error.HTTPError as error:
            if error.code in (429, 500, 502, 503) and attempt < 2:
                time.sleep(5 * (attempt + 1)); continue
            raise SystemExit(f"Google refused the request: HTTP {error.code} ({error.read().decode('utf-8', 'replace')[:200]}). Nothing further was sent.")
    raise SystemExit("Google did not answer.")


def main() -> None:
    script, work = Path(sys.argv[1]), Path(sys.argv[2])
    cache = Path(sys.argv[3]) if len(sys.argv) > 3 else work / "gemini-cache"
    keep = Path(sys.argv[4]) if len(sys.argv) > 4 else work / "voice_lines"
    key = os.environ.get("GOOGLE_TTS_API_KEY", "").strip()
    lines = json.loads(script.read_text(encoding="utf-8"))["lines"]
    for folder in (work, cache, keep):
        folder.mkdir(parents=True, exist_ok=True)
    parts, starts, pos, report, rate = [], [], 0.0, [], 24000
    for index, (text, gap) in enumerate(zip(lines, GAPS), 1):
        k = cache_key(text); wav_path, meta_path = cache / f"{k}.wav", cache / f"{k}.json"
        if wav_path.is_file() and meta_path.is_file():
            with wave.open(str(wav_path)) as w:
                rate = w.getframerate(); pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
            source = "cache (no call)"
        else:
            if not key:
                raise SystemExit("GOOGLE_TTS_API_KEY is not set and this line is not cached.")
            raw, rate, tokens = call_google(text, key)
            with wave.open(str(wav_path), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(raw)
            pcm = np.frombuffer(raw, dtype="<i2")
            meta_path.write_text(json.dumps({"text": text, "model": MODEL, "voice": VOICE, "prompt": PROMPT, "endpoint": "aiplatform (Agent Platform / Vertex AI)",
                "characters": len(PROMPT) + len(text), "tokens": tokens, "seconds": round(len(pcm) / rate, 2), "created": datetime.now(UTC).isoformat(timespec="seconds")},
                ensure_ascii=False, indent=1), encoding="utf-8")
            source = f"Google call ({tokens} tokens)"
        for suffix in (".wav", ".json"):
            (keep / f"line{index}{suffix}").write_bytes((cache / f"{k}{suffix}").read_bytes())
        samples = speech.trim((pcm.astype(np.float32) / 32768.0), rate, threshold=0.01, lead=0.03, tail=0.08)
        starts.append(round(pos, 2)); parts += [samples, np.zeros(int(gap * rate), dtype=np.float32)]; pos += len(samples) / rate + gap
        report.append(f"line {index}: {len(samples) / rate:.1f}s from {source}")
        print(report[-1], flush=True)
    voice = np.concatenate(parts)
    np.save(work / "voice.npy", voice)
    (work / "voice.json").write_text(json.dumps({"rate": rate, "starts": starts, "dur": len(voice) / rate}))
    print("total %.1f s; scene starts %s" % (len(voice) / rate, starts))


if __name__ == "__main__":
    main()
