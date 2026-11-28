"""Standalone audio builder for the Rani Lakshmibai reel.

Voice : Kokoro (offline Hindi female voice) rendered line by line.
Score : tanpura drone, strings, sarangi-like lead, dhol/taiko war drums, all synthesised here.
SFX   : hooves, sword clash, cannon, whoosh, neigh (synthesised).
Output: public/audio/{voice,mix}.wav and src/data/timeline.json (scene frames + word timings).
Run   : ../../.venv-benchmark/bin/python tools/make_audio.py
"""
import json, os, re, subprocess, sys, unicodedata
from pathlib import Path
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
REPO = ROOT.parents[1]
SR = 44100
FPS = 30
rng = np.random.default_rng(1857)
spec = json.loads((ROOT / "tools/script.json").read_text())
TOTAL = float(spec["totalSeconds"])
N = int(TOTAL * SR)

# T3 (kahani plan): KAHANI_CLEAR=1 (default) uses the clear chain from src/tubeforge/rendering/kahani/mastering.py; KAHANI_CLEAR=0
# reproduces the original foggy chain (voice reverb, np.tanh x2, linear resampling) for A/B. KAHANI_AUDIO_OUT redirects the wavs,
# KOKORO_MODEL selects int8 (default) or fp32 weights.
CLEAR = os.environ.get("KAHANI_CLEAR", "1") == "1"
OUT = Path(os.environ.get("KAHANI_AUDIO_OUT", ROOT / "public/audio"))
KOKORO_MODEL = os.environ.get("KOKORO_MODEL", str(REPO / "models/kokoro-v1.0.int8.onnx"))
sys.path.insert(0, str(REPO / "src"))
from tubeforge.rendering.kahani import mastering  # noqa: E402


def nfc(s): return unicodedata.normalize("NFC", s)


# ---------------------------------------------------------------- voice
def resample(a, sr_from, sr_to):
    n = int(len(a) * sr_to / sr_from)
    return np.interp(np.linspace(0, len(a) - 1, n), np.arange(len(a)), a).astype(np.float32)


def trim(a, sr, thr=0.012):
    idx = np.where(np.abs(a) > thr)[0]
    return a[max(idx[0] - int(0.02 * sr), 0): idx[-1] + int(0.05 * sr)] if len(idx) else a


def synth_lines(speed):
    import hashlib
    cache = ROOT / "tools/.cache"; cache.mkdir(exist_ok=True)
    k = None
    out = []
    for sc in spec["scenes"]:
        for ln in sc["lines"]:
            key = hashlib.sha1(f"{ln['text']}|{speed}|{spec['voice']}|{int(CLEAR)}|{Path(KOKORO_MODEL).name}".encode()).hexdigest()[:16]
            fp = cache / f"{key}.npy"
            if fp.exists():
                a = np.load(fp)
            else:
                if k is None:
                    from kokoro_onnx import Kokoro
                    k = Kokoro(KOKORO_MODEL, str(REPO / "models/voices-v1.0.bin"))
                a, sr = k.create(ln["text"], voice=spec["voice"], speed=speed, lang="hi")
                a = trim(mastering.resample_soxr(a, sr, SR) if CLEAR else resample(a, sr, SR), SR)
                np.save(fp, a)
            out.append((sc["id"], ln, a))
            print(f"  scene {sc['id']}: {len(a)/SR:.2f}s  {ln['text'][:30]}")
    return out


def word_times(text, dur):
    """Split a line's duration across words by letter weight; a comma/dash leaves a short pause."""
    words = text.split()
    w = []
    for x in words:
        core = re.sub(r"[^ऀ-ॿ\w]", "", x)
        wt = max(len(core), 2) * (1.0)
        pause = 0.0
        if x[-1] in ",।!?-—": pause = 0.10
        w.append((x, wt, pause))
    tot_pause = sum(p for _, _, p in w[:-1])
    speak = max(dur - tot_pause, 0.2)
    sw = sum(wt for _, wt, _ in w)
    t, res = 0.0, []
    for i, (x, wt, p) in enumerate(w):
        d = speak * wt / sw
        res.append({"word": x, "start": t, "end": t + d})
        t += d + (p if i < len(w) - 1 else 0)
    return res


# ---------------------------------------------------------------- synth helpers
def env(n, a=0.005, d=0.3, curve=4.0):
    t = np.arange(n) / SR
    return np.minimum(t / max(a, 1e-4), 1) * np.exp(-t / max(d, 1e-4) * curve / 4)


def lowpass(x, fc):
    # one-pole x2
    al = 1 - np.exp(-2 * np.pi * fc / SR)
    y = np.empty_like(x); s = 0.0
    for i in range(len(x)):  # slow but short signals only
        s += al * (x[i] - s); y[i] = s
    return y


def fast_lp(x, fc, order=2):
    """FFT brickwall-ish low-pass for long signals."""
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 / (1 + (f / fc) ** (2 * order))
    return np.fft.irfft(X, len(x)).astype(np.float32)


def fast_hp(x, fc, order=2):
    X = np.fft.rfft(x); f = np.fft.rfftfreq(len(x), 1 / SR)
    X *= 1 - 1 / (1 + (f / fc) ** (2 * order))
    return np.fft.irfft(X, len(x)).astype(np.float32)


def add(buf, clip, t, gain=1.0, pan=0.0):
    i = int(t * SR)
    if i < 0:
        clip = clip[-i:]; i = 0
    if i >= buf.shape[1] or len(clip) == 0: return
    j = min(i + len(clip), buf.shape[1])
    seg = clip[: j - i] * gain
    buf[0, i:j] += seg * (1 - max(pan, 0)); buf[1, i:j] += seg * (1 + min(pan, 0))


def drum(freq0=110, freq1=48, d=0.55, noise=0.25, click=0.4):
    n = int(d * SR); t = np.arange(n) / SR
    f = freq1 + (freq0 - freq1) * np.exp(-t * 18)
    ph = 2 * np.pi * np.cumsum(f) / SR
    y = np.sin(ph) * np.exp(-t * 6.5)
    y += noise * fast_lp(rng.standard_normal(n).astype(np.float32), 900) * np.exp(-t * 30)
    y += click * fast_hp(rng.standard_normal(n).astype(np.float32), 2500) * np.exp(-t * 120) * 0.3
    return y.astype(np.float32)


def tabla_tick(f=420, d=0.12):
    n = int(d * SR); t = np.arange(n) / SR
    return (np.sin(2 * np.pi * f * (1 + 0.25 * np.exp(-t * 40)) * t) * np.exp(-t * 35)).astype(np.float32)


def hoof(vol=1.0):
    n = int(0.09 * SR); t = np.arange(n) / SR
    thump = np.sin(2 * np.pi * (140 - 60 * t / 0.09) * t) * np.exp(-t * 55)
    tick = fast_hp(rng.standard_normal(n).astype(np.float32), 1800) * np.exp(-t * 90) * 0.35
    return ((thump + tick) * vol).astype(np.float32)


def sword_clash(d=1.4):
    n = int(d * SR); t = np.arange(n) / SR
    y = np.zeros(n, np.float32)
    for f, a, dec in [(2310, 1, 5), (3470, .8, 6), (4980, .6, 8), (6620, .45, 10), (9100, .3, 14), (1650, .7, 4)]:
        y += (a * np.sin(2 * np.pi * f * t + rng.random() * 6.28) * np.exp(-t * dec)).astype(np.float32)
    y += fast_hp(rng.standard_normal(n).astype(np.float32), 3000) * np.exp(-t * 40) * 0.8
    return (y * 0.35).astype(np.float32)


def unsheath(d=0.7):
    n = int(d * SR); t = np.arange(n) / SR
    noise = fast_hp(rng.standard_normal(n).astype(np.float32), 3500)
    sweep = (0.2 + 0.8 * (t / d)) * np.exp(-((t / d - 0.7) ** 2) * 6)
    ring = np.sin(2 * np.pi * (3000 + 3500 * t / d) * t) * (t / d) ** 2 * np.exp(-t * 3) * 0.3
    return ((noise * sweep * 0.5 + ring)).astype(np.float32)


def whoosh(d=0.9, up=True):
    n = int(d * SR); t = np.arange(n) / SR
    x = rng.standard_normal(n).astype(np.float32)
    lo = fast_lp(x, 700) * 0.9; hi = fast_lp(x, 5000) - lo
    cur = (t / d) if up else (1 - t / d)
    e = np.sin(np.pi * np.clip(t / d, 0, 1)) ** 2
    return ((lo * (1 - cur) + hi * cur) * e * 0.6).astype(np.float32)


def cannon(d=2.2):
    n = int(d * SR); t = np.arange(n) / SR
    f = 35 + 70 * np.exp(-t * 9)
    y = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 2.2)
    y += fast_lp(rng.standard_normal(n).astype(np.float32), 600) * np.exp(-t * 6) * 0.9
    return (y * 0.9).astype(np.float32)


def neigh(d=1.1):
    n = int(d * SR); t = np.arange(n) / SR
    f0 = 520 + 420 * np.sin(np.pi * np.clip(t / d, 0, 1)) ** 0.6 - 250 * (t / d) ** 2
    f0 *= 1 + 0.025 * np.sin(2 * np.pi * 28 * t)
    ph = np.cumsum(2 * np.pi * f0 / SR)
    y = sum(np.sin(h * ph) / h for h in range(1, 14))
    # vowel-like formants
    Y = np.fft.rfft(y); fr = np.fft.rfftfreq(n, 1 / SR)
    Y *= (np.exp(-((fr - 900) / 350) ** 2) * 1.0 + np.exp(-((fr - 2300) / 500) ** 2) * 0.6 + 0.05)
    y = np.fft.irfft(Y, n)
    y += 0.12 * fast_hp(rng.standard_normal(n).astype(np.float32), 2000) * np.sin(np.pi * np.clip(t / d, 0, 1))
    return (y / np.abs(y).max() * 0.5 * np.sin(np.pi * np.clip(t / d, 0, 1)) ** 0.4).astype(np.float32)


def pluck(freq, d=3.0, bright=1.0):
    n = int(d * SR); t = np.arange(n) / SR
    y = sum(np.sin(2 * np.pi * freq * h * t * (1 + 0.0004 * h * h)) * (1 / h ** 1.1) * np.exp(-t * (0.8 + 0.5 * h) / bright) for h in range(1, 12))
    return (y * np.minimum(t / 0.01, 1)).astype(np.float32)


def saw_pad(freqs, d, vib=0.0, detune=0.004, cutoff=1400):
    n = int(d * SR); t = np.arange(n) / SR
    y = np.zeros(n)
    for f in freqs:
        for dt in (-detune, 0, detune):
            ph = 2 * np.pi * f * (1 + dt) * np.cumsum(1 + vib * np.sin(2 * np.pi * 5.2 * t) / (2 * np.pi * 5.2) * 0 + vib * 0.01 * np.sin(2 * np.pi * 5.2 * t)) / SR
            y += 2 * ((ph / (2 * np.pi)) % 1) - 1
    y = fast_lp(y.astype(np.float32), cutoff)
    a = np.minimum(t / 1.2, 1) * np.minimum((d - t) / 1.5, 1)
    return (y * a / (len(freqs) * 3)).astype(np.float32)


def sarangi(freq, d, gl_from=None):
    n = int(d * SR); t = np.arange(n) / SR
    f = np.full(n, float(freq))
    if gl_from: f = freq + (gl_from - freq) * np.exp(-t * 14)
    f *= 1 + 0.012 * np.sin(2 * np.pi * 5.6 * t) * np.minimum(t / 0.4, 1)
    ph = np.cumsum(2 * np.pi * f / SR)
    y = sum(np.sin(h * ph) / h ** 0.9 for h in range(1, 9))
    y = fast_lp(y.astype(np.float32), 2600)
    a = np.minimum(t / 0.08, 1) * np.minimum((d - t) / 0.25, 1)
    return (y * a * 0.35).astype(np.float32)


def reverb(x, wet=0.18, rt=1.6):
    n = int(rt * SR); t = np.arange(n) / SR
    ir = rng.standard_normal(n).astype(np.float32) * np.exp(-t * 5.0 / rt)
    ir = fast_lp(ir, 5000); ir[0] = 0
    outL = np.fft.irfft(np.fft.rfft(x, len(x) + n) * np.fft.rfft(ir, len(x) + n))[: len(x)]
    return (x * (1 - wet) + outL * wet * 4).astype(np.float32)


# ---------------------------------------------------------------- build
def main():
    speed = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
    print("Synthesising voice…")
    lines = synth_lines(speed)
    voice_total = sum(len(a) for _, _, a in lines) / SR
    print(f"voice total {voice_total:.1f}s")

    # place lines: intro 0.5 s, gap inside scene 0.35 s, slack between scenes
    n_scenes = len(spec["scenes"])
    inner_gap = 0.30
    tail = 1.6
    lead = 0.55
    inner = sum(max(len(spec["scenes"][i]["lines"]) - 1, 0) for i in range(n_scenes)) * inner_gap
    slack = TOTAL - lead - tail - voice_total - inner
    if slack < 0.2 * (n_scenes - 1):
        print("!! voice too long for 55 s; re-run with speed > 1"); sys.exit(1)
    # weights: bigger dramatic pauses before scene 3 (death), 4 and 7
    wts = np.array([1.0, 1.0, 1.4, 1.4, 1.0, 1.0])  # gaps after scenes 1..6
    gaps = slack * wts / wts.sum()

    voice = np.zeros(N, np.float32)
    t = lead
    timeline_words, scene_first, scene_last = [], {}, {}
    prev_scene = None
    for sid, ln, a in lines:
        if prev_scene is not None and sid != prev_scene:
            t += gaps[prev_scene - 1]
        elif prev_scene is not None:
            t += inner_gap
        i = int(t * SR); voice[i:i + len(a)] += a
        wt = word_times(nfc(ln["text"]), len(a) / SR)
        keys = {nfc(k) for k in ln["keys"]}
        for w in wt:
            core = re.sub(r"[^ऀ-ॿ\w]", "", w["word"])
            timeline_words.append({"word": w["word"], "start": round(t + w["start"], 3), "end": round(t + w["end"], 3),
                                   "hl": core in keys or any(k in core for k in keys if len(k) > 2), "scene": sid})
        scene_first.setdefault(sid, t); scene_last[sid] = t + len(a) / SR
        t += len(a) / SR
        prev_scene = sid

    # scene boundaries (seconds): scene i starts 0.45 s before its first word; scene 1 at 0
    starts = [0.0] + [scene_first[s] - 0.45 for s in range(2, n_scenes + 1)]
    ends = starts[1:] + [TOTAL]
    # snap to frames
    sf_ = [round(s * FPS) for s in starts] + [round(TOTAL * FPS)]
    scenes = [{"id": i + 1, "name": spec["scenes"][i]["name"], "from": sf_[i], "to": sf_[i + 1],
               "voiceStart": round(scene_first[i + 1], 3), "voiceEnd": round(scene_last[i + 1], 3)} for i in range(n_scenes)]
    (ROOT / "src/data").mkdir(exist_ok=True)
    (ROOT / "src/data/timeline.json").write_text(json.dumps({"fps": FPS, "totalFrames": sf_[-1], "scenes": scenes, "words": timeline_words}, ensure_ascii=False, indent=1))

    # voice polish: legacy = soft saturation + room; clear = EQ + gentle compression, no reverb, no saturation
    OUT.mkdir(parents=True, exist_ok=True)
    if CLEAR:
        v = mastering.polish_voice(voice, SR)
        v = v / np.abs(v).max() * 0.9
    else:
        v = fast_hp(voice, 90)
        v = np.tanh(v * 1.6) / 1.2  # soft compression
        v = reverb(v, wet=0.14, rt=1.3)
        v = v / np.abs(v).max() * 0.9
    sf.write(OUT / "voice.wav", v, SR)

    # ---------------- score (stereo)
    mus = np.zeros((2, N), np.float32)
    S = {s["id"]: (s["from"] / FPS, s["to"] / FPS) for s in scenes}
    D2, A2, D3 = 73.42, 110.0, 146.83
    # tanpura drone, whole piece (Pa-Sa-Sa-Sa cycle ~ 2.4 s)
    tt = 0.0
    while tt < TOTAL - 1:
        for k, (f, g) in enumerate([(A2, .8), (D3, .55), (D3, .55), (D2, .9)]):
            add(mus, pluck(f, 3.2), tt + k * 0.6, g * 0.22, pan=(-0.3 if k % 2 else 0.3))
        tt += 2.4
    # strings pad: Dm - Bb - Gm - A (sombre, Phrygian colour via Eb in sc.3)
    prog = [([146.83, 174.61, 220.0], 0), ([116.54, 146.83, 174.61], 1), ([98.0, 123.47, 146.83], 2), ([110.0, 138.59, 164.81], 3)]
    seg = TOTAL / 8
    for i in range(8):
        ch, _ = prog[i % 4]
        pad = saw_pad(ch, seg + 1.5, cutoff=900 + 600 * (i % 3))
        add(mus, pad, i * seg - 0.5, 0.32, pan=0.15)
    # sarangi lead phrases (raga Bhairavi-ish: D Eb F G A Bb C)
    notes = {"D": 293.66, "E": 311.13, "F": 349.23, "G": 392.0, "A": 440.0, "B": 466.16, "C": 523.25, "d": 587.33, "a": 220.0}
    def phrase(t0, seq, gain=0.5):
        tt = t0
        for nm, dur, gl in seq:
            add(mus, sarangi(notes[nm], dur, gl and notes[gl]), tt, gain, pan=-0.2); tt += dur * 0.92
    phrase(S[1][0] + 0.0, [("A", .5, None), ("d", .9, "A"), ("C", .6, None), ("B", 1.2, "C")], 0.45)
    phrase(S[2][0] + 0.4, [("D", .8, None), ("F", .6, None), ("G", .9, "F"), ("A", 1.6, "G")], 0.35)
    phrase(S[3][0] + 0.2, [("A", 1.4, None), ("G", .8, None), ("F", .8, None), ("E", 2.0, "F")], 0.4)
    phrase(S[7][0] + 0.3, [("A", 1.1, None), ("C", .7, "A"), ("d", 1.6, "C"), ("C", .7, None), ("B", .9, None), ("A", 2.6, "B")], 0.5)
    phrase(S[7][0] + 6.3, [("d", 1.2, None), ("a", 2.5, "d")], 0.35)

    # ---------------- war drums (subtle, per-scene energy)
    def pattern(t0, t1, step, accents, vol, f0=110, f1=48):
        tt, k = t0, 0
        while tt < t1:
            hit = accents[k % len(accents)]
            if hit: add(mus, drum(f0, f1), tt, vol * hit, pan=0.05)
            k += 1; tt += step
    pattern(S[1][0] + 0.1, S[1][1], 0.40, [1, .0, .6, .0, .8, .0, .6, .5], 0.36)       # galloping entry
    pattern(S[2][0], S[2][1], 1.2, [0.5, 0, 0, 0], 0.16)                                   # calm heartbeat
    pattern(S[3][0], S[3][1], 1.5, [0.9, 0, 0, 0], 0.22, 90, 42)                             # slow toll
    pattern(S[4][0], S[4][1], 0.6, [1, 0, .5, .6], 0.28)                                     # tension
    pattern(S[5][0], S[5][1], 0.5, [1, .0, .5, .5, .8, .0, .5, .5], 0.36)                    # march
    pattern(S[6][0], S[6][1], 0.30, [1, .4, .7, .4, .9, .4, .7, .6], 0.40)                   # battle
    pattern(S[7][0], S[7][0] + 3.0, 1.2, [0.45, 0, 0, 0], 0.16, 90, 42)                      # fading heartbeat
    for tt in np.arange(S[5][0], S[6][1], 0.5):                                              # tabla ticks over march/battle
        add(mus, tabla_tick(430 + 40 * ((int(tt * 2)) % 3)), tt + 0.25, 0.10, pan=-0.15)

    # ---------------- sfx (anchored to spoken words / on-screen events)
    sfx = np.zeros((2, N), np.float32)
    OV = 10 / FPS
    def ws(scene, text, nth=0):
        hits = [w for w in timeline_words if w["scene"] == scene and text in w["word"]]
        return hits[min(nth, len(hits) - 1)]["start"] if hits else S[scene][0] + 1.0
    def clk(scene, c):  # scene clock (frame/30 inside its sequence) -> absolute seconds
        return S[scene][0] - (0 if scene == 1 else OV) + c
    # scene 1: neigh + gallop, unsheath as she rears
    add(sfx, neigh(), S[1][0] + 0.5, 0.45)
    for tt in np.arange(S[1][0] + 0.2, S[1][0] + 4.6, 0.40):
        for o, g in [(0, 1), (.1, .8), (.2, .9), (.28, .7)]: add(sfx, hoof(), tt + o, 0.30 * g)
    add(sfx, unsheath(), S[1][0] + 4.5, 0.5)
    add(sfx, sword_clash(), S[1][0] + 5.1, 0.22)
    # scene 3: toll at the death
    add(sfx, drum(80, 38, 1.2), ws(3, "बसे"), 0.55)
    add(sfx, whoosh(1.4, up=False), ws(3, "बसे") + 0.1, 0.3)
    add(sfx, drum(70, 34, 1.4), ws(3, "संकट") - 0.1, 0.5)
    # scene 4: unsheath, then the clash on the roar
    add(sfx, sword_clash(), ws(4, "गरजी"), 0.35)
    add(sfx, unsheath(), ws(4, "दूँगी") - 0.9, 0.5)
    add(sfx, sword_clash(), ws(4, "दूँगी") - 0.15, 0.3)
    # scene 5: women raise swords, cannon on 'topen'
    add(sfx, sword_clash(), ws(5, "औरतों") + 0.3, 0.2)
    add(sfx, unsheath(), ws(5, "औरतों") + 0.1, 0.3)
    add(sfx, cannon(), ws(5, "तोपें") + 0.25, 0.42)
    # scene 6
    for c, g in [(0.75, .55), (1.45, .4), (2.05, .45)]:
        add(sfx, cannon(), clk(6, c), g * 0.7)
    for c in [0.5, 1.0, 1.5, 2.0]:
        add(sfx, whoosh(0.25, up=True), clk(6, c), 0.12)
    b2 = clk(6, max(ws(6, "बेटे") - clk(6, 0) - 0.15, 2.0))
    b3 = ws(6, "ग्वालियर") - 0.5
    for tt in np.arange(b2 + 0.2, b3 + 0.6, 0.34):
        for o, g in [(0, 1), (.1, .8), (.2, .9)]: add(sfx, hoof(), tt + o, 0.26 * g)
    add(sfx, neigh(), b2 + 0.2, 0.35)
    for off in [0.5, 1.2, 2.0, 2.6, 3.4, 4.2]: add(sfx, sword_clash(), b3 + off, 0.24, pan=rng.uniform(-.5, .5))
    add(sfx, cannon(), b3 + 1.1, 0.3)
    add(sfx, neigh(), b3 + 0.8, 0.35)
    # scene 7: quiet, a low note when she is gone
    add(sfx, drum(80, 38, 1.6), ws(7, "वीरगति"), 0.4)
    # transitions
    for sn in range(2, n_scenes + 1): add(sfx, whoosh(0.9, up=True), S[sn][0] - 0.65, 0.5)
    add(sfx, drum(80, 38, 1.2), S[7][0] - 0.1, 0.5)

    # ---------------- mix with voice-driven ducking
    fade = np.minimum(np.arange(N) / (0.8 * SR), 1) * np.minimum((N - np.arange(N)) / (2.0 * SR), 1)
    if CLEAR:
        # bed carved out of the speech bands, ducked 11 dB (80 ms attack, 300 ms release), 20 dB under the voice; no saturation
        bed, info = mastering.place_bed((mus * fade).astype(np.float32), v, SR)
        # effects are background too: lower, and ducked under speech (partly, so a cannon on a word is still felt)
        fx_gain = mastering.duck_gain(v, SR)
        fx = sfx * float(os.environ.get("KAHANI_SFX", "0.3")) * (1 - 0.6 * (1 - fx_gain))[None, :]
        mix = np.stack([v, v]) + bed + fx
        print("clear chain:", info)
        sf.write(OUT / "_pre.wav", mix.T, SR, subtype="FLOAT")
        mastering.master_two_pass(OUT / "_pre.wav", OUT / "mix.wav", rate=44100)
        (OUT / "_pre.wav").unlink(missing_ok=True)
    else:
        vlev = np.abs(voice)
        k = int(0.12 * SR)
        env_v = np.convolve(vlev, np.ones(k) / k, mode="same")[::441]
        env_v = np.interp(np.arange(N), np.arange(len(env_v)) * 441, env_v)
        duck = 1 - 0.55 * np.clip(env_v / 0.05, 0, 1)
        duck = fast_lp(duck.astype(np.float32), 6)
        music = mus * duck * fade * 0.85
        mix = np.stack([v, v]) * 1.0 + music * 0.75 + sfx * 0.6
        mix = np.tanh(mix * 0.9)
        sf.write(OUT / "_pre.wav", mix.T, SR)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(OUT / "_pre.wav"),
                        "-af", "loudnorm=I=-14:TP=-1.5:LRA=9", "-ar", "44100", str(OUT / "mix.wav")], check=True)
        (OUT / "_pre.wav").unlink(missing_ok=True)
    out = subprocess.run(["ffmpeg", "-i", str(OUT / "mix.wav"), "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
    print([l for l in out.splitlines() if "I:" in l or "Peak:" in l][-2:])
    print("scenes:", [(s["id"], round(s["from"] / FPS, 2), round(s["to"] / FPS, 2)) for s in scenes])


if __name__ == "__main__":
    main()
