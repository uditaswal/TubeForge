import json, sys, subprocess
from pathlib import Path
import numpy as np
sys.path.insert(0, "src")
from tubeforge.media import mix, dramatic_cue as dc, voice as _v
g = Path("/home/uditaswal/tmp/gita"); bgm = Path("/home/uditaswal/tmp/bgm")
meta = json.load(open(g/"voice.json")); rate = meta["rate"]; v = np.load(g/"voice.npy")
def load(path, rate):
    r = subprocess.run(["ffmpeg","-v","error","-i",str(path),"-ac","1","-ar",str(rate),"-f","f32le","-"],capture_output=True,check=True)
    return np.frombuffer(r.stdout,dtype=np.float32).copy()
bed = load(bgm/"ending.mp3", rate)[: len(v)+rate]
res = mix.narration_mix(v, rate, bed)
beats=[dc.TimedBeat(meta["starts"][3]-0.35,("dramatic",),"silence_beat",0.6),
       dc.TimedBeat(meta["starts"][3]-0.15,("dramatic",),"impact",1.0),
       dc.TimedBeat(meta["starts"][5]-0.1,("dramatic",),"impact",0.5)]
stinger = dc.resolve_brand_stinger({dc.BRAND_STINGER_CONFIG_KEY: None})   # None: no Penguin Club file supplied, skipped
cues = dc.derive_cues(beats, include_brand_stinger=stinger is not None)
voice_stem = res.voice if res.voice.ndim==1 else res.voice.mean(0)
bed_placed = res.bed if res.bed.ndim==1 else res.bed.mean(0)
duck = dc.ducking_envelope(cues, len(bed_placed), rate)
import math
t=np.arange(len(bed_placed))/rate
gaps=np.zeros_like(t)
for a,b in zip(meta["starts"][1:]+[meta["dur"]], meta["starts"][1:]+[meta["dur"]]):
    pass
swell=np.ones_like(t)
for k in meta["starts"][1:]:
    swell+=0.9*np.exp(-((t-(k-0.2))/0.45)**2)   # bed lifts into every new line
swell*=1+0.25*np.sin(2*math.pi*t/9.0)           # slow breathing
bed_B=bed_placed*duck*swell*2.0                 # about +6 dB louder than variant A
m = (voice_stem + bed_B).astype(np.float32)
boom = load(bgm/"boom.mp3", rate)[: int(3*rate)]
boom = boom/ max(np.abs(boom).max(),1e-6)
def put(sig, at, gain):
    i=int(at*rate); n=min(len(boom), len(sig)-i); sig[i:i+n]+= boom[:n]*gain
for c in cues:
    if c.kind=="impact": put(m, c.time_s, 0.45*c.intensity)
tick=boom[: int(0.12*rate)]*np.linspace(1,0,int(0.12*rate))
for k in meta["starts"][1:]:
    i=int((k-0.05)*rate); m[i:i+len(tick)]+=tick*0.12
print("cues", [(c.kind, round(c.time_s,2), c.intensity) for c in cues])
raw = g/"mix_raw_B.wav"
import wave
pcm=(np.clip(m,-1,1)*32767).astype("<i2")
with wave.open(str(raw),"wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
info = mix.master_or_glue(raw, g/"final_B.wav", rate=rate)
print(json.dumps(info, default=str)[:600])
