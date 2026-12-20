"""v4 video: reference-style rhythm. Each beat is cut into ~2.4 s shots, each a different framing (wide/close/detail) of the beat's still,
hard cuts, slow push inside every shot. Writes cuts.json (cut times and kinds) for the sound design."""
import argparse
import json, subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tubeforge.media import mastering, word_timing
from tubeforge.rendering.illustrated.renderer import phrase_timings
parser = argparse.ArgumentParser()
parser.add_argument("--script", type=Path, help="Original v4 narration JSON with its lines array")
parser.add_argument("--model", type=Path, help="Installed multilingual faster-whisper directory")
args = parser.parse_args()
W = Path("/home/uditaswal/tmp/v4"); S = Path("/home/uditaswal/docker/projects/tubeforge/Youtube_Video_Producer/data/proofs/shantanu_v4/stills")
meta = json.load(open(W/"voice.json")); st = meta["starts"]; total = meta["dur"]; ends = st[1:] + [total]
imgs = ["01","02","03","04","05","06","07","07"]
# crop windows as (x, y, s): top-left corner and width fraction (height uses the same fraction, so 9:16 is kept); s >= 0.6 keeps detail
FR = {"01": [(0,0,1),(0,0.30,0.62),(0.0,0.12,0.75),(0.0,0.38,0.60)],   # was (0,0,0.62): tree filled the frame and the king sat at the bottom edge
      "02": [(0,0,1),(0.38,0.06,0.60),(0.0,0.36,0.62),(0.30,0.20,0.65)],
      "03": [(0,0,1),(0.40,0.08,0.60),(0.0,0.08,0.60),(0.2,0.25,0.7)],
      "04": [(0,0,1),(0.05,0.03,0.65),(0.40,0.05,0.60),(0.0,0.25,0.62)],
      "05": [(0,0,1),(0.0,0.38,0.62),(0.40,0.08,0.60),(0.2,0.2,0.7)],
      "06": [(0,0,1),(0.38,0.0,0.62),(0.0,0.12,0.60),(0.1,0.35,0.62)],
      "07": [(0,0,1),(0.20,0.0,0.62),(0.34,0.22,0.62),(0.1,0.1,0.8)]}
caps = [["Ek raja ne saat bache|nadi mein behte dekhe,","Aur ek shabd nahi bola.|Kyun?"],
 ["Raja Shantanu ne Ganga ko|bas ek baar dekha,","aur seedha simp ban gaye."],
 ["Ganga boli, shaadi karungi,|par ek shart hai.","Main kuch bhi karun,|tum sawal nahi poochoge.","Poocha, toh main|chali jaungi."],
 ["Pehla beta hua,|Ganga use nadi mein le gayi.","Shantanu chup rahe.|Aise saat bete."],
 ["Aathve par Shantanu se|raha nahi gaya.","Ruko! Ye kya|kar rahi ho?"],
 ["Ganga muskurayi.|Ye aath Vasu the,","shraap se dharti|par aaye the.","Main inhe mukt|kar rahi thi."],
 ["Aathva beta bach gaya.|Wahi bana Bhishma.","Shart tooti, aur|Mahabharat ki|neev pad gayi."],
 ["Par Bhishma ne aisi|kaun si kasam khayi","ki poora khandaan|uljh gaya?","Next part mein|dekhe."]]
FT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"; FPS = 24; TARGET = 2.4
shots = []                                   # (start, dur, image, crop)
for i, (a, b) in enumerate(zip(st, ends)):
    k = max(1, round((b-a)/TARGET)); d = (b-a)/k
    for j in range(k):
        shots.append((a + j*d, d, imgs[i], FR[imgs[i]][j % len(FR[imgs[i]])], j == 0))
inputs, f = [], []
for n, (t0, d, im, (cx, cy, cs), first) in enumerate(shots):
    frames = int(d*FPS) + 2; inputs += ["-loop","1","-t",f"{d+0.2:.2f}","-i",str(S/f"{im}.png")]
    z = "1+0.0012*on" if n % 2 == 0 else "1.10-0.0012*on"
    f.append(f"[{n}]crop=iw*{cs}:ih*{cs}:iw*{cx}:ih*{cy},scale=1188:2112:flags=lanczos,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s=1080x1920:fps={FPS},setsar=1,trim=duration={d:.3f},setpts=PTS-STARTPTS[v{n}]")
f.append("".join(f"[v{n}]" for n in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0[cat]")
draw = []
if args.script:
    texts = json.loads(args.script.read_text())["lines"]
else:
    # Both v4 voice providers save the exact spoken text beside each cached line.
    texts = []
    for i in range(len(st)):
        sidecar = W / "voice_lines" / f"line{i + 1}.json"
        if not sidecar.is_file():
            texts = []
            break
        texts.append(json.loads(sidecar.read_text())["text"])
voice_ends = st[1:] + [meta.get("voice_end", total)]
aligned_words = ()
if texts:
    lines = [word_timing.LineSpan(text, a, b, i)
             for i, (text, a, b) in enumerate(zip(texts, st, voice_ends, strict=True))]
    voice = mastering.resample_soxr(np.load(W / "voice.npy"), meta["rate"], word_timing.SAMPLE_RATE)
    aligned_words = word_timing.align_local_lines(None, lines, model_dir=args.model, audio_16k=voice).words
else:
    import logging
    logging.warning("No narration transcript for alignment. Supply --script ORIGINAL.json for caption sync.")
for i, phr in enumerate(caps):
    words = [w for w in aligned_words if w.scene == i]
    for cue in phrase_timings(phr, st[i], ends[i], words, scene=i, count_bars=True):
        for k, line in enumerate(cue.phrase.split("|")):
            draw.append(f"drawtext=fontfile={FT}:text='{line.replace(chr(39), '')}':fontcolor=yellow:fontsize=60:borderw=7:bordercolor=black:x=(w-text_w)/2:y=h-{500-k*98}:enable='gte(t,{cue.start:.3f})*lt(t,{cue.end:.3f})'")
f.append("[cat]" + ",".join(draw) + "[vout]")
(W/"filter4.txt").write_text(";\n".join(f))
json.dump({"cuts": [{"t": round(s[0], 2), "beat_start": s[4]} for s in shots[1:]], "n": len(shots)}, open(W/"cuts.json", "w"))
na = len(shots)
cmd = ["ffmpeg","-v","error","-y",*inputs,"-i",str(W/"final.wav"),"-filter_complex_script",str(W/"filter4.txt"),"-map","[vout]","-map",f"{na}:a","-t",f"{total:.2f}",
       "-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(W/"shantanu_ganga_v4.mp4")]
subprocess.run(["nice","-n","15"] + cmd, check=True); print("shots", na)
