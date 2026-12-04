import json, sys, subprocess
from pathlib import Path
import numpy as np
sys.path.insert(0, "src")
from tubeforge.media import mix, voice as _v
g = Path("/home/uditaswal/tmp/gita"); bgm = Path("/home/uditaswal/tmp/bgm")
meta = json.load(open(g/"voice.json")); rate = meta["rate"]; v = np.load(g/"voice.npy")
def load(path, rate):
    r = subprocess.run(["ffmpeg","-v","error","-i",str(path),"-ac","1","-ar",str(rate),"-f","f32le","-"],capture_output=True,check=True)
    return np.frombuffer(r.stdout,dtype=np.float32).copy()
bed = load(bgm/"ending.mp3", rate)[: len(v)+rate]
res = mix.narration_mix(v, rate, bed)
m = res.mix if res.mix.ndim==1 else res.mix.mean(0)
boom = load(bgm/"boom.mp3", rate)[: int(3*rate)]
boom = boom/ max(np.abs(boom).max(),1e-6)
def put(sig, at, gain):
    i=int(at*rate); n=min(len(boom), len(sig)-i); sig[i:i+n]+= boom[:n]*gain
m = m.copy(); put(m, meta["starts"][3]-0.15, 0.45); put(m, meta["starts"][5]-0.1, 0.25)
raw = g/"mix_raw.wav"
import wave
pcm=(np.clip(m,-1,1)*32767).astype("<i2")
with wave.open(str(raw),"wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
info = mix.master_or_glue(raw, g/"final.wav", rate=rate)
print(json.dumps(info, default=str)[:600])
