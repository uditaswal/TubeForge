#!/usr/bin/env python3
"""Same three lines with Gemini TTS on Vertex, using the gcloud login token (no key file is read).

usage: gemini_tts.py lines.json OUTDIR MODEL   (appends one row per call to OUTDIR/usage.jsonl)
"""
import base64
import json
import subprocess
import sys
import time
import urllib.request
import wave
from pathlib import Path

PROJECT = "tubeforge-prod-2026"
VOICES = {"her": ["Sulafat", "Vindemiatrix"], "him": ["Algenib", "Umbriel"]}
STYLE = {
    "l1": "Say softly in natural Hindi, a wife at night, gently hurt and worried, not theatrical, normal speaking pace:",
    "l2": "Say in natural Hindi, voice trembling, close to tears, quiet and intimate, at a brisk natural pace with only a tiny pause:",
    "l3": "Say in natural Hindi, a tired ashamed husband, low and broken, quiet, at a natural pace with no long pauses:",
}


def main() -> None:
    lines = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    model = sys.argv[3]
    out.mkdir(parents=True, exist_ok=True)
    token = subprocess.check_output([str(Path.home() / ".local/bin/gcloud"), "auth", "print-access-token"], text=True).strip()
    url = (f"https://aiplatform.googleapis.com/v1/projects/{PROJECT}/locations/global/"
           f"publishers/google/models/{model}:generateContent")
    for line_id, line in lines.items():
        for voice in VOICES[line["who"]]:
            body = {
                "contents": [{"role": "user", "parts": [{"text": f"{STYLE[line_id]}\n{line['text']}"}]}],
                "generationConfig": {"responseModalities": ["AUDIO"],
                                     "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}},
            }
            request = urllib.request.Request(url, json.dumps(body).encode(), {
                "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            start = time.monotonic()
            try:
                with urllib.request.urlopen(request, timeout=120) as response:
                    data = json.load(response)
            except urllib.error.HTTPError as error:
                print(line_id, voice, error.code, error.read()[:300])
                continue
            wall = time.monotonic() - start
            part = data["candidates"][0]["content"]["parts"][0]["inlineData"]
            path = out / f"gemini_{line_id}_{line['who']}_{voice.lower()}.wav"
            with wave.open(str(path), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(24000)
                handle.writeframes(base64.b64decode(part["data"]))
            with wave.open(str(path)) as handle:
                seconds = handle.getnframes() / handle.getframerate()
            usage = data.get("usageMetadata", {})
            row = {"file": path.name, "model": model, "voice": voice, "line": line_id,
                   "input_tokens": usage.get("promptTokenCount"), "output_tokens": usage.get("candidatesTokenCount"),
                   "wall_s": round(wall, 2), "audio_s": round(seconds, 2),
                   "output_tokens_per_s": round((usage.get("candidatesTokenCount") or 0) / wall, 1)}
            with (out / "usage.jsonl").open("a") as handle:
                handle.write(json.dumps(row) + "\n")
            print(json.dumps(row))


if __name__ == "__main__":
    main()
