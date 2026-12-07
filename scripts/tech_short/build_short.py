#!/usr/bin/env python3
"""Build a tech Short from a spec: Chirp 3 HD voice (cached) -> timeline -> Chromium frames -> ffmpeg mix. Guide: docs/tech-short.md

    PYTHONPATH=src .venv-benchmark/bin/python scripts/tech_short/build_short.py SPEC.json OUT_DIR --music FILE [--stage audio|frames|mux|all]
"""
from __future__ import annotations
import argparse, json, subprocess, sys, wave, shutil, re
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
FPS, W, H = 30, 1080, 1920
GAP, HOOK_GAP, TAIL, LEAD = 0.35, 0.7, 2.6, 0.3


def read_wav(path):
    with wave.open(str(path)) as w:
        raw = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768
        return raw if w.getnchannels() == 1 else raw.reshape(-1, w.getnchannels()).mean(1), w.getframerate()


def active_window(x, rate, thr=0.01):
    idx = np.nonzero(np.abs(x) > thr)[0]
    return (idx[0] / rate, idx[-1] / rate) if len(idx) else (0.0, len(x) / rate)


def synth(spec, out):
    from tubeforge.providers.voice import google_tts as g
    client = g.GoogleTtsClient(g.default_root())
    clips = []
    for i, text in enumerate(spec["lines"], 1):
        s = client.synthesize_chirp(text, voice=spec["voice"], language_code=spec["language"], speaking_rate=1.0)
        p = out / f"line{i:02d}.wav"
        p.write_bytes(s.wav if hasattr(s, "wav") else s.audio)
        clips.append(read_wav(p))
    return clips


def timeline(spec, clips):
    rate = clips[0][1]
    pos, parts, scenes, words = LEAD, [np.zeros(int(LEAD * rate), np.float32)], [], []
    for i, ((x, r), text) in enumerate(zip(clips, spec["lines"])):
        a, b = active_window(x, r)
        x = x[int(max(0, a - 0.05) * r): int((b + 0.08) * r)]
        start = pos
        parts.append(x)
        toks = text.split()
        wts = np.array([len(t) + (6 if t[-1] in ",.?" else 0) for t in toks], float)
        edges = start + np.concatenate([[0], np.cumsum(wts)]) / wts.sum() * (len(x) / r)
        grp = [toks[j:j + 4] for j in range(0, len(toks), 4)]
        gi = np.repeat(np.arange(len(grp)), [len(q) for q in grp])
        for j, t in enumerate(toks):
            words.append({"w": t, "s": float(edges[j]), "e": float(edges[j + 1]), "g": f"{i}-{gi[j]}"})
        end = start + len(x) / r
        gap = HOOK_GAP if i == 0 else GAP
        if i < len(clips) - 1:
            parts.append(np.zeros(int(gap * r), np.float32)); pos = end + gap
        scenes.append({"a": start - 0.15, "b": 0.0, "voice_start": start, "voice_end": end})
    for i in range(len(scenes) - 1):
        scenes[i]["b"] = scenes[i + 1]["a"] + 0.05
    voice_end = scenes[-1]["voice_end"]
    total = voice_end + TAIL
    scenes[-1]["b"] = total
    scenes[0]["a"] = 0.0
    parts.append(np.zeros(int(TAIL * rate), np.float32))
    voice = np.concatenate(parts)
    return voice, rate, {"scenes": scenes, "words": words, "total": total, "voice_end": voice_end, "fps": FPS}


def write_wav(path, x, rate):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def frames(tl, html, out, user_dir):
    shutil.copy(html, out.parent / 'scenes.html'); shutil.copy(HERE / 'Inter-Variable.ttf', out.parent / 'Inter-Variable.ttf'); html = out.parent / 'scenes.html'
    from playwright.sync_api import sync_playwright
    n = int(tl["total"] * FPS)
    ff = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                           "-c:v", "libx264", "-preset", "medium", "-crf", "17", "-pix_fmt", "yuv420p", "-r", str(FPS), str(out)], stdin=subprocess.PIPE)
    with sync_playwright() as p:
        br = p.chromium.launch_persistent_context(str(user_dir), executable_path="/usr/bin/chromium", args=["--no-sandbox", "--disable-gpu"], viewport={"width": W, "height": H})
        try:
            page = br.new_page()
            page.goto(html.as_uri()); page.evaluate("document.fonts.ready")
            page.evaluate(f"window.TL={json.dumps(tl)}")
            for f in range(n):
                page.evaluate(f"setT({f / FPS})")
                ff.stdin.write(page.screenshot(type="jpeg", quality=92))
        finally:
            br.close()
    ff.stdin.close(); ff.wait()


def mix(voice_wav, music, total, out_wav):
    """Voice + quiet bed (ducked under speech), then a measured two-pass loudnorm to -14 LUFS / TP -2."""
    pre = (f"[1:a]atrim=0:{total + 1:.2f},asetpts=PTS-STARTPTS,aloop=loop=-1:size=2e9,atrim=0:{total:.2f},volume=0.22,"
           f"lowpass=f=5500,afade=t=in:d=2,afade=t=out:st={total - 3:.2f}:d=3[m];"
           "[0:a]asplit=2[v][sc];[m][sc]sidechaincompress=threshold=0.02:ratio=6:attack=40:release=500[md];"
           "[v][md]amix=inputs=2:normalize=0:duration=first")
    tmp = out_wav.with_name("premix.wav")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(voice_wav), "-i", str(music), "-filter_complex", pre, "-ar", "48000", "-ac", "2", str(tmp)], check=True)
    first = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(tmp), "-af", "loudnorm=I=-14:TP=-2:LRA=7:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True, check=True).stderr
    m = json.loads(re.findall(r"\{[^{}]*\}", first)[-1])
    ln = (f"loudnorm=I=-14:TP=-2:LRA=7:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}:"
          f"measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(tmp), "-af", ln, "-ar", "48000", "-ac", "2", str(out_wav)], check=True)
    tmp.unlink()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("spec", type=Path); ap.add_argument("out", type=Path); ap.add_argument("--music", type=Path)
    ap.add_argument("--stage", default="all", choices=["audio", "frames", "mux", "all"])
    ap.add_argument("--scenes", type=Path, default=HERE / "scenes_jwt.html")
    a = ap.parse_args()
    spec = json.loads(a.spec.read_text()); out = a.out.resolve(); out.mkdir(parents=True, exist_ok=True)
    if a.stage in ("audio", "all"):
        clips = synth(spec, out)
        voice, rate, tl = timeline(spec, clips)
        write_wav(out / "voice.wav", voice, rate)
        (out / "timeline.json").write_text(json.dumps(tl, indent=1))
        print("voice", round(tl["voice_end"], 1), "total", round(tl["total"], 1))
    tl = json.loads((out / "timeline.json").read_text())
    if a.stage in ("frames", "all"):
        frames(tl, a.scenes, out / "video.mp4", out / "chrome-techshort-profile")
        shutil.rmtree(out / "chrome-techshort-profile", ignore_errors=True)
    if a.stage in ("mux", "all"):
        mix(out / "voice.wav", a.music, tl["total"], out / "audio.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(out / "video.mp4"), "-i", str(out / "audio.wav"), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-shortest", "-movflags", "+faststart", str(out / "final.mp4")], check=True)
        print("final", out / "final.mp4")


if __name__ == "__main__":
    sys.exit(main())
