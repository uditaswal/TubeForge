"""v4 step 1: join the cached Chirp 3 HD lines (chirp3_lines.py) into voice.npy / voice.json with the preset pauses and a closing tail.

    python v4_01_voice_chirp3.py <chirp3 lines dir> <work dir> [<tail seconds>]

Nothing is sent to Google here: it reads the stored line files only. voice.json carries rate, scene starts, total duration (voice plus
tail) and voice_end, so the audio step can lift the theme after the last word.
"""
import json, sys, wave
from pathlib import Path

import numpy as np

sys.path.insert(0, "src")
from tubeforge.media import speech

GAPS = [0.80, 0.40, 0.40, 0.45, 0.35, 0.55, 0.50, 0.0]   # longer pause after the hook question and the reveal
lines_dir, work = Path(sys.argv[1]), Path(sys.argv[2])
tail = float(sys.argv[3]) if len(sys.argv) > 3 else 3.2
parts, starts, pos, rate = [], [], 0.0, None
for n, gap in enumerate(GAPS, 1):
    with wave.open(str(lines_dir / f"line{n}.wav")) as w:
        rate = rate or w.getframerate(); assert w.getframerate() == rate
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    clip = speech.trim(pcm, rate, threshold=0.008, lead=0.03, tail=0.08)
    starts.append(round(pos, 2)); parts += [clip, np.zeros(int(gap * rate), dtype=np.float32)]; pos += len(clip) / rate + gap
voice_end = pos
voice = np.concatenate(parts + [np.zeros(int(tail * rate), dtype=np.float32)])
np.save(work / "voice.npy", voice)
(work / "voice.json").write_text(json.dumps({"rate": rate, "starts": starts, "dur": len(voice) / rate, "voice_end": round(voice_end, 2)}))
print("rate", rate, "| voice %.1f s + tail %.1f s = %.1f s | scene starts %s" % (voice_end, tail, len(voice) / rate, starts))
