"""v2 step 1: narration for the Shantanu-Ganga short through the shared Kokoro stage (hm_omega, a little slower)."""
import json, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, "src")
from tubeforge.media import voice
W = Path("/home/uditaswal/tmp/v2"); root = Path("/home/uditaswal/docker/projects/tubeforge/Youtube_Video_Producer")
lines = json.load(open(W/"script.json"))["lines"]
GAPS = [0.80, 0.40, 0.40, 0.45, 0.35, 0.55, 0.50, 0.0]   # longer pause after the hook question and the reveal
tts = voice.kokoro_tts(root/"models/kokoro-v1.0.int8.onnx", root/"models/voices-v1.0.bin", speed=0.97, lang="hi")
parts, starts, pos = [], [], 0.0
for t, gap in zip(lines, GAPS):
    s, rate = tts(t, "hm_omega"); starts.append(round(pos, 2))
    parts += [s, np.zeros(int(gap*rate), dtype=np.float32)]; pos += len(s)/rate + gap
v = np.concatenate(parts); np.save(W/"voice.npy", v)
json.dump({"rate": rate, "starts": starts, "dur": len(v)/rate}, open(W/"voice.json", "w"))
print(round(len(v)/rate, 1), starts)
