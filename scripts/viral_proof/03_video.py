import json, subprocess
from pathlib import Path
g=Path("/home/uditaswal/tmp/gita"); S=Path("/home/uditaswal/tmp/stills")
meta=json.load(open(g/"voice.json")); st=meta["starts"]; total=meta["dur"]
ends=st[1:]+[total]
imgs=["01-night-desk.png","01-krishna-and-arjun.png","02-blank-scorecard.png","01-krishna-and-arjun.png","03-dawn-planner.png","02-student-rank-list.png"]
motion=["in","in","in","out","in","in"]
anchor=[("iw/2-(iw/zoom/2)","ih/2-(ih/zoom/2)"),("iw*0.35-(iw/zoom*0.35)","ih/2-(ih/zoom/2)"),("iw/2-(iw/zoom/2)","ih*0.55-(ih/zoom*0.55)"),("iw*0.8-(iw/zoom*0.8)","ih*0.35-(ih/zoom*0.35)"),("iw/2-(iw/zoom/2)","ih/2-(ih/zoom/2)"),("iw*0.6-(iw/zoom*0.6)","ih/2-(ih/zoom/2)")]
caps=[("Marks ka stress|prep kha raha hai","Gita ka ek shlok|raasta dikhata hai"),
("Shri Krishna Arjun ko|karm samjhate hain","Apne kaam par|tumhara haq hai"),
("Phal matlab|result","Sirf result ke liye|kaam mat karo"),
("Ye raha|plot twist","Result pakka nahi|phir bhi kaam mat chhodo"),
("Rank predict|karne se achha","Ek mock question|solve karo"),
("Kal ka result|abhi lock nahi","Aaj ka plan|agla step likho")]
import random
random.seed(7)
def embers(n=22):
    out=[]
    for k in range(n):
        x0=random.randint(40,1000); sp=random.randint(110,240); off=random.randint(0,2000); sz=random.choice((22,30,40,54)); ph=random.random()*6; fr=random.uniform(1.0,2.6); amp=random.randint(20,60); al=random.choice((0.35,0.5,0.65))
        out.append(f"drawtext=fontfile=/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf:text='\u25cf':fontcolor=0xFFA53A@{al}:fontsize={sz}:x='{x0}+{amp}*sin(t*{fr:.2f}+{ph:.2f})':y='1960-mod(t*{sp}+{off},2100)'")
    return out
FT="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"; FPS=24; X=0.3
f=[]; inputs=[]
for i,(a,b) in enumerate(zip(st,ends)):
    d=(b-a)+(X if i<5 else 0); n=int(d*FPS)+2
    inputs+=["-loop","1","-t",f"{d+0.2:.2f}","-i",str(S/imgs[i])]
    z=f"1+0.0013*on" if motion[i]=="in" else f"1.30-0.0013*on"
    ax,ay=anchor[i]
    f.append(f"[{i}]scale=1188:2112,zoompan=z='{z}':x='{ax}':y='{ay}':d={n}:s=1080x1920:fps={FPS},setsar=1[v{i}]")
cur="v0"; off=0.0
for i in range(1,6):
    off+= (ends[i-1]-st[i-1]); 
    f.append(f"[{cur}][v{i}]xfade=transition=fade:duration={X}:offset={off:.2f}[x{i}]"); cur=f"x{i}"
draw=[]
for i,(c1,c2) in enumerate(caps):
    a,b=st[i],ends[i]; mid=a+(b-a)*0.5
    for (txt,t0,t1) in ((c1,a+0.15,mid),(c2,mid,b-0.1)):
        for k,line in enumerate(txt.split("|")):
            line=line.replace("'","")
            draw.append(f"drawtext=fontfile={FT}:text='{line}':fontcolor=yellow:fontsize=66:borderw=7:bordercolor=black:x=(w-text_w)/2:y=h-{520-k*100}:enable='between(t,{t0:.2f},{t1:.2f})'")
f.append(f"[{cur}]"+",".join(embers()+draw)+"[vout]")
(g/"filter.txt").write_text(";\n".join(f))
cmd=["ffmpeg","-v","error","-y",*inputs,"-i",str(g/"final.wav"),"-filter_complex_script",str(g/"filter.txt"),"-map","[vout]","-map",f"{6}:a","-t",f"{total:.2f}","-c:v","libx264","-preset","veryfast","-crf","20","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-movflags","+faststart",str(g/"gita_short_embers.mp4")]
subprocess.run(["nice","-n","10"]+cmd,check=True)
print("ok")
