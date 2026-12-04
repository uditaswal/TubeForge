"""v2 step 3: still-per-beat video (no particle overlay), phrase captions timed by length, muxed with the mastered audio."""
import json, subprocess
from pathlib import Path
W = Path("/home/uditaswal/tmp/v2"); S = Path("/home/uditaswal/tmp/stills2")
meta = json.load(open(W/"voice.json")); st = meta["starts"]; total = meta["dur"]; ends = st[1:] + [total]
imgs = ["01","02","03","04","05","06","07","07"]
mot = ["in","in","in","in","in","in","in","out"]
anc = ["iw*0.30-(iw/zoom*0.30)","iw*0.55-(iw/zoom*0.55)","iw*0.50-(iw/zoom*0.50)","iw*0.40-(iw/zoom*0.40)","iw*0.45-(iw/zoom*0.45)","iw*0.50-(iw/zoom*0.50)","iw*0.50-(iw/zoom*0.50)","iw*0.50-(iw/zoom*0.50)"]
caps = [["Ek raja ne saat bache|nadi mein behte dekhe,","Aur ek shabd nahi bola.|Kyun?"],
 ["Raja Shantanu ne Ganga ko|bas ek baar dekha,","aur seedha simp ban gaye."],
 ["Ganga boli, shaadi karungi,|par ek shart hai.","Main kuch bhi karun,|tum sawal nahi poochoge.","Poocha, toh main|chali jaungi."],
 ["Pehla beta hua,|Ganga use nadi mein le gayi.","Shantanu chup rahe.|Aise saat bete."],
 ["Aathve par Shantanu se|raha nahi gaya.","Ruko! Ye kya|kar rahi ho?"],
 ["Ganga muskurayi.|Ye aath Vasu the,","shraap se dharti|par aaye the.","Main inhe mukt|kar rahi thi."],
 ["Aathva beta bach gaya.|Wahi bana Bhishma.","Shart tooti, aur|Mahabharat ki|neev pad gayi."],
 ["Par Bhishma ne aisi|kaun si kasam khayi","ki poora khandaan|uljh gaya? Part 2 mein."]]
FT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"; FPS = 24; X = 0.35
inputs, f = [], []
for i, (a, b) in enumerate(zip(st, ends)):
    d = (b - a) + (X if i < 7 else 0); n = int(d*FPS) + 2
    inputs += ["-loop","1","-t",f"{d+0.3:.2f}","-i",str(S/f"{imgs[i]}.png")]
    z = "1+0.0011*on" if mot[i] == "in" else "1.28-0.0011*on"
    f.append(f"[{i}]scale=1188:2112,zoompan=z='{z}':x='{anc[i]}':y='ih/2-(ih/zoom/2)':d={n}:s=1080x1920:fps={FPS},setsar=1[v{i}]")
cur, off = "v0", 0.0
for i in range(1, 8):
    off += ends[i-1] - st[i-1]
    f.append(f"[{cur}][v{i}]xfade=transition=fade:duration={X}:offset={off:.2f}[x{i}]"); cur = f"x{i}"
draw = []
for i, phr in enumerate(caps):
    a, b = st[i] + 0.1, ends[i] - 0.15; weights = [len(p) for p in phr]; tot = sum(weights); t0 = a
    for p, wgt in zip(phr, weights):
        t1 = t0 + (b - a)*wgt/tot
        for k, line in enumerate(p.split("|")):
            draw.append(f"drawtext=fontfile={FT}:text='{line.replace(chr(39), '')}':fontcolor=yellow:fontsize=60:borderw=7:bordercolor=black:x=(w-text_w)/2:y=h-{500-k*98}:enable='between(t,{t0:.2f},{t1:.2f})'")
        t0 = t1
f.append(f"[{cur}]" + ",".join(draw) + "[vout]")
(W/"filter.txt").write_text(";\n".join(f))
cmd = ["ffmpeg","-v","error","-y",*inputs,"-i",str(W/"final.wav"),"-filter_complex_script",str(W/"filter.txt"),"-map","[vout]","-map","8:a","-t",f"{total:.2f}",
       "-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(W/"shantanu_ganga_v2.mp4")]
subprocess.run(["nice","-n","10"] + cmd, check=True); print("ok")
