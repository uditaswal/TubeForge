"""v2 step 2: music bed (flute -> operator-supplied 'important scenes' track), river ambience, cue-driven SFX, spine master."""
import json, sys, subprocess, wave
from pathlib import Path
import numpy as np
sys.path.insert(0, "src")
from tubeforge.media import mix, dramatic_cue as dc
W = Path("/home/uditaswal/tmp/v4"); SFX = W/"sfx"
M = Path("/home/uditaswal/docker/projects/tubeforge/tubeforge-dev/data/music/mahabharata-intake")
meta = json.load(open(W/"voice.json")); rate = meta["rate"]; st = meta["starts"]; dur = meta["dur"]; VE = meta.get("voice_end", dur-3.2)
v = np.load(W/"voice.npy"); n = len(v)
def load(p, ss=0.0, t=None):
    cmd = ["ffmpeg","-v","error","-ss",str(ss),"-i",str(p)] + (["-t",str(t)] if t else []) + ["-ac","1","-ar",str(rate),"-f","f32le","-"]
    return np.frombuffer(subprocess.run(cmd, capture_output=True, check=True).stdout, dtype=np.float32).copy()
def fade(x, a, b):
    x = x.copy(); fa, fb = int(a*rate), int(b*rate)
    if fa: x[:fa] *= np.linspace(0, 1, fa)
    if fb: x[-fb:] *= np.linspace(1, 0, fb)
    return x
T5 = st[4]
flute = fade(load(next(M.glob("yellowtunes_bansuri*")), 30, T5+3), 1.5, 3.0)
epic = fade(load(next(M.glob("misc_lamour-toujours*"))), 2.0, 3.0)
bed = np.zeros(n+rate*2, dtype=np.float32)
bed[:len(flute)] += flute[:len(bed)]
s2 = int((T5-1.2)*rate); e = min(len(bed), s2+len(epic)); bed[s2:e] += epic[:e-s2]*1.1
bed = fade(bed[:n+rate], 0.5, 2.5)
res = mix.narration_mix(v, rate, bed)
voice_stem = res.voice if res.voice.ndim == 1 else res.voice.mean(0)
bed_p = res.bed if res.bed.ndim == 1 else res.bed.mean(0)
beats = [dc.TimedBeat(st[1]-0.75, ("dramatic",), "impact", 0.8),          # after the hook question
         dc.TimedBeat(st[4]-1.2,  ("dramatic",), "riser", 0.7),           # into 'Ruko!'
         dc.TimedBeat(st[4]-0.30, ("dramatic",), "silence_beat", 1.0),    # hard quiet right before 'Ruko!'
         dc.TimedBeat(st[4],      ("dramatic",), "impact", 1.0),
         dc.TimedBeat(st[5]-0.30, ("dramatic",), "silence_beat", 0.7),
         dc.TimedBeat(st[5],      ("dramatic",), "impact", 0.8),          # the reveal (bell)
         dc.TimedBeat(st[6],      ("dramatic",), "impact", 0.7)]          # Bhishma named
stinger = dc.resolve_brand_stinger({dc.BRAND_STINGER_CONFIG_KEY: None})  # no Penguin Club sting file: skipped
cues = dc.derive_cues(beats, include_brand_stinger=stinger is not None)
duck = dc.ducking_envelope(cues, len(bed_p), rate)
# music breathes: low while the narrator speaks, swelling into the pauses (the reels' music swells between lines)
k = int(0.05*rate); env = np.sqrt(np.convolve(voice_stem**2, np.ones(k)/k, mode="same"))
speaking = np.clip((env - 0.02)/0.04, 0, 1)
def smooth(x, a, r):
    out = np.empty_like(x); y = 0.0; ca = np.exp(-1/(a*rate)); cr = np.exp(-1/(r*rate))
    for i, v_ in enumerate(x): y = (ca*y + (1-ca)*v_) if v_ > y else (cr*y + (1-cr)*v_); out[i] = y
    return out
speak_s = smooth(speaking[:len(bed_p)], 0.15, 0.45)
tt = np.arange(len(bed_p))/rate
arc = np.interp(tt, [0, T5-1.5, T5, st[7], VE, VE+0.6, dur], [3.7, 3.7, 8.2, 8.2, 8.2, 12.0, 11.0])   # theme lifts after the last word   # quiet and intimate, then the climax opens up
swell = (0.45 + 1.25*(1 - speak_s))*arc
m = (voice_stem + bed_p*duck*swell)[:n].astype(np.float32)
def place(x, snd, t, g):
    i = int(t*rate); k = min(len(snd), len(x)-i)
    if k > 0 and i >= 0: x[i:i+k] += snd[:k]*g
boom, whoosh, bell, rise, river, thud, swish, tick = (load(SFX/f"{k}.wav") for k in ("boom","whoosh","bell","rise","river","thud","swish","tick"))
rv = np.tile(river, int(T5*rate/len(river))+2)[:int(T5*rate)]; place(m, fade(rv, 1.0, 2.0), 0.0, 0.20)
for c in cues:
    if c.kind == "impact":
        if abs(c.time_s-st[5]) < 0.01: place(m, bell, c.time_s, 0.35); place(m, boom, c.time_s, 0.25)
        else: place(m, boom, c.time_s, 0.55*c.intensity)
    if c.kind == "riser": place(m, rise, c.time_s, 0.45)
cuts = json.load(open(W/"cuts.json"))["cuts"]
for ci, c in enumerate(cuts):                       # a sound on every cut, like the reference reels (a hit every ~1.7 s)
    t = c["t"]
    if c["beat_start"]: place(m, whoosh, t-0.18, 0.16); place(m, thud, t, 0.38)
    else: place(m, [swish, tick, thud][ci % 3], t-0.04 if ci % 3 == 0 else t, [0.20, 0.22, 0.26][ci % 3])
place(m, bell, VE+0.10, 0.40); place(m, boom, VE+0.10, 0.45); place(m, rise, VE-1.0, 0.25)   # closing hit on "dekhe" + the theme swell
m[int((dur-1.6)*rate):] *= np.linspace(1, 0, len(m)-int((dur-1.6)*rate)).astype(np.float32)   # fade the theme out
print("cut hits", len(cuts))
raw = W/"mix_raw.wav"; pcm = (np.clip(m, -1, 1)*32767).astype("<i2")
with wave.open(str(raw), "wb") as w: w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
info = mix.master_or_glue(raw, W/"final.wav", rate=rate)
sp = speak_s > 0.8; rms = lambda x: float(np.sqrt(np.mean(x**2))+1e-9)
bed_final = (bed_p*duck*swell)[:n]
for name, a, b in (("first half", 0, T5), ("climax", T5, st[7])):
    ia, ib = int(a*rate), int(b*rate); mk = sp[ia:ib]
    print(name, "music under voice while speaking: %.1f dB" % (20*np.log10(rms(voice_stem[ia:ib][mk[:ib-ia]])/rms(bed_final[ia:ib][mk[:ib-ia]]))))
print("cues", [(c.kind, round(c.time_s, 1)) for c in cues]); print(json.dumps(info.get("mastered_measurement"), default=str))
