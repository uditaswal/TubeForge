#!/usr/bin/env python3
"""Patch how a word is pronounced in a finished long-form voice track, without re-rendering the picture.

    respell.py config/longform-tech/<video> data/longform-tech/<video> --word AI --say "A I" \\
        [--borrow-chunk b000_0 --reference "Maintainable: a new engineer, or an A I agent, can change it."]

Each chunk that contains ``--word`` is voiced again with the spelling ``--say`` (Chirp, cached, billed only for new text), shrunk or
stretched to the exact length of the old chunk, level-matched and written back into ``voice.wav``. Nothing moves, so the picture, cues
and captions stay valid (words inside a patched chunk can sit up to ~0.1 s off their cue). For a chunk where the model keeps getting the
word wrong in its own context, ``--borrow-chunk`` cuts the word out of the ``--reference`` sentence (an approved take) and splices it
in, taking or giving the length from the silence after the chunk.

Afterwards run: make.py <folder> <out> --stages audio,mux.   The original track is kept as voice.before-<word>.wav.
Pronunciation overrides (custom_pronunciations) are rejected by Google's endpoint for this voice, so spelling is the only lever.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from tubeforge.media import mastering  # noqa: E402
from tubeforge.pipeline import longform_tech as lf  # noqa: E402

RATE = 48000


def rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x)))) + 1e-9


def stretch_to(x: np.ndarray, n: int) -> np.ndarray:
    """Pitch-preserving change of length to exactly ``n`` samples (ffmpeg atempo)."""
    ratio = len(x) / n
    if abs(ratio - 1) < 0.002:
        y = x
    else:
        with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
            a, b = Path(tmp) / "a.wav", Path(tmp) / "b.wav"
            sf.write(str(a), x, RATE, subtype="FLOAT")
            chain = []
            r = ratio
            while r > 2.0 or r < 0.5:
                step = 2.0 if r > 2 else 0.5
                chain.append(f"atempo={step}")
                r /= step
            chain.append(f"atempo={r:.6f}")
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a), "-filter:a", ",".join(chain), str(b)], check=True)
            y = sf.read(str(b), dtype="float32")[0]
    y = y[:n] if len(y) >= n else np.concatenate([y, np.zeros(n - len(y), np.float32)])
    return y.astype(np.float32)


def fade(x: np.ndarray, ms: float = 12) -> np.ndarray:
    k = min(len(x) // 2, int(RATE * ms / 1000))
    x = x.copy()
    x[:k] *= np.linspace(0, 1, k, dtype=np.float32)
    x[len(x) - k:] *= np.linspace(1, 0, k, dtype=np.float32)
    return x


def voiced(client, spec, text) -> np.ndarray:
    r = client.synthesize_chirp(text, voice=spec["voice"], language_code=spec["language"], speaking_rate=spec.get("speaking_rate", 1.0))
    with tempfile.NamedTemporaryFile(suffix=".wav", dir=os.environ.get("TMPDIR"), delete=False) as f:
        f.write(getattr(r, "audio", None) or r.wav)
    x, rate = lf.read_wav(Path(f.name))
    os.unlink(f.name)
    x = lf.trim(x, rate)
    return mastering.resample_soxr(x, rate, RATE).astype(np.float32)


def borrowed_word(client, spec, reference: str, say: str) -> np.ndarray:
    """The respelled word, cut out of an approved reference sentence by forced alignment."""
    from faster_whisper import WhisperModel
    x = voiced(client, spec, reference.replace("AI", say))
    y = mastering.resample_soxr(x, RATE, 16000).astype(np.float32)
    segs, _ = WhisperModel("small", device="cpu", compute_type="int8", cpu_threads=2).transcribe(y, language="en", word_timestamps=True)
    words = [(w.word.strip(" .,;:!?").lower(), w.start, w.end) for sg in segs for w in sg.words]
    squash = say.replace(" ", "").lower()
    for i, (t, st, en) in enumerate(words):
        if t == squash:
            a, b = st, en
        elif t == say.split()[0].lower() and i + 1 < len(words) and words[i + 1][0] == say.split()[-1].lower():
            a, b = st, words[i + 1][2]
        else:
            continue
        return fade(x[max(0, int((a - 0.02) * RATE)): int((b + 0.03) * RATE)], 8)
    raise SystemExit(f"could not find {say!r} in the reference sentence")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--word", required=True)
    ap.add_argument("--say", required=True, help='the spelling to voice instead, e.g. "A I"')
    ap.add_argument("--borrow-chunk", action="append", default=[], help="chunk file (e.g. b000_0) to patch by splicing the word from --reference")
    ap.add_argument("--reference", default="")
    ap.add_argument("--review", type=Path, default=None, help="folder for before/after clips of every patched chunk")
    ap.add_argument("--dry-run", action="store_true", help="list the chunks and the characters that would be billed; call nothing")
    a = ap.parse_args()
    work = a.out.resolve()
    spec = json.loads((a.folder / "spec.json").read_text(encoding="utf-8"))
    beats = lf.parse_script(a.folder / spec["script"])
    records = json.loads((work / "voice.json").read_text(encoding="utf-8"))
    timeline = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    pattern = re.compile(rf"\b{re.escape(a.word)}\b")
    voice, _ = lf.read_wav(work / "voice.wav")
    _, placed = lf.assemble(beats, records, work)
    targets = [p for p in placed if pattern.search(p["text"])]
    chars = sum(len(pattern.sub(a.say, p["text"])) for p in targets if p["wav"][:-4] not in a.borrow_chunk)
    print(f"{len(targets)} chunks contain {a.word!r}; {chars} characters would be voiced again (cached text is free)")
    if a.dry_run:
        return 0
    from tubeforge.providers.voice import google_tts as g
    client = g.GoogleTtsClient(g.default_root())
    backup = work / f"voice.before-{a.word}.wav"
    if not backup.exists():
        shutil.copy(work / "voice.wav", backup)
    original = voice.copy()
    snippet = borrowed_word(client, spec, a.reference, a.say) if a.borrow_chunk else None
    words_of = {}
    for w in timeline["words"]:
        words_of.setdefault(w["b"], []).append(w)
    for p in targets:
        s, e = int(round(p["start"] * RATE)), int(round(p["end"] * RATE))
        old = original[s:e]
        name = p["wav"][:-4]
        if name in a.borrow_chunk:
            ws = [w for w in words_of[p["beat"]] if p["start"] - .05 <= w["s"] and w["e"] <= p["end"] + .05 and w["w"].strip(".,;:!?") == a.word]
            w = ws[0]
            i0, i1 = int(w["s"] * RATE) - 480, int(w["e"] * RATE) + 480
            around = np.concatenate([original[max(s, i0 - 4800):i0], original[i1:i1 + 4800]])
            word = snippet * min(2.0, max(0.5, rms(around) / rms(snippet)))
            x = 12 * RATE // 1000
            new = np.concatenate([original[s:i0], word, original[i1:e]])
            gap = int(RATE * 0.3)
            delta = len(new) - len(old)
            if delta > gap - int(0.1 * RATE):
                raise SystemExit(f"{name}: the borrowed word is {delta / RATE:.2f}s longer than the original; not enough silence after the chunk")
            end = e + gap
            patch = np.concatenate([new, np.zeros(end - s - len(new), np.float32)])
            patch[:x] = original[s:s + x]
            voice[s:end] = patch
            how = f"word spliced, {delta / RATE:+.2f}s taken from the pause after it"
        else:
            new = voiced(client, spec, pattern.sub(a.say, p["text"]))
            ratio = len(new) / len(old)
            new = stretch_to(new, len(old))
            new *= min(2.0, max(0.5, rms(old) / rms(new)))
            voice[s:e] = fade(new, 6)
            how = f"voiced again, tempo x{ratio:.3f}" + ("  (CHECK: more than 6% change)" if abs(ratio - 1) > 0.06 else "")
        print(f"{name}: {how}")
        if a.review:
            a.review.mkdir(parents=True, exist_ok=True)
            for tag, seg in (("before", original), ("after", voice)):
                sf.write(str(a.review / f"{name}-{tag}.wav"), seg[max(0, s - RATE // 4): e + RATE // 4], RATE)
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(a.review / f"{name}-{tag}.wav"), "-ac", "1", "-b:a", "96k", str(a.review / f"{name}-{tag}.mp3")], check=True)
                (a.review / f"{name}-{tag}.wav").unlink()
    sf.write(str(work / "voice.wav"), voice, RATE, subtype="PCM_16")
    print("voice.wav patched; original kept as", backup.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
