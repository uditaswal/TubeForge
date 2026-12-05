"""v3 step 1: reference-style rhythm. Each beat is cut into ~2.4 s shots, each a different framing (wide/close/detail) of the beat's still,
hard cuts, slow push inside every shot. Writes cuts.json (cut times and kinds) for the sound design."""
import json, subprocess
from pathlib import Path
W = Path("/home/uditaswal/tmp/v4"); S = Path("/home/uditaswal/docker/tubeforge/Youtube_Video_Producer/data/proofs/shantanu_v4/stills")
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
for i, phr in enumerate(caps):
    a, b = st[i] + 0.1, ends[i] - 0.15; weights = [len(p) for p in phr]; tot = sum(weights); t0 = a
    for p, wgt in zip(phr, weights):
        t1 = t0 + (b - a)*wgt/tot
        for k, line in enumerate(p.split("|")):
            draw.append(f"drawtext=fontfile={FT}:text='{line.replace(chr(39), '')}':fontcolor=yellow:fontsize=60:borderw=7:bordercolor=black:x=(w-text_w)/2:y=h-{500-k*98}:enable='between(t,{t0:.2f},{t1:.2f})'")
        t0 = t1
f.append("[cat]" + ",".join(draw) + "[vout]")
(W/"filter4.txt").write_text(";\n".join(f))
json.dump({"cuts": [{"t": round(s[0], 2), "beat_start": s[4]} for s in shots[1:]], "n": len(shots)}, open(W/"cuts.json", "w"))
na = len(shots)
cmd = ["ffmpeg","-v","error","-y",*inputs,"-i",str(W/"final.wav"),"-filter_complex_script",str(W/"filter4.txt"),"-map","[vout]","-map",f"{na}:a","-t",f"{total:.2f}",
       "-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(W/"shantanu_ganga_v4.mp4")]
subprocess.run(["nice","-n","15"] + cmd, check=True); print("shots", na)
