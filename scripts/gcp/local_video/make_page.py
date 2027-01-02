"""Write the side-by-side review page for the local-vs-Veo test. usage: make_page.py data/hosted/gcp_test"""
import html, sys
from pathlib import Path
root = Path(sys.argv[1])

def video(path, label):
    if not (root / path).is_file():
        return f"<figure><div class=none>not rendered</div><figcaption>{html.escape(label)}</figcaption></figure>"
    return f'<figure><video controls playsinline preload=metadata src="{path}"></video><figcaption>{html.escape(label)}</figcaption></figure>'

def section(title, items):
    return f"<h2>{html.escape(title)}</h2><div class=row>{''.join(video(*i) for i in items)}</div>"

body = [section("Finished clips", [("final/clip_ltx.mp4", "Local: LTX-2.3 (10 s)"), ("final/clip_s2v.mp4", "Local: Wan 2.2 S2V (10 s)"), ("final/clip_veo.mp4", "Veo 3.1, own voices (12 s)"), ("final/clip_ltx_gemini.mp4", "LTX with Gemini voices"), ("final/clip_ltx_gemini_music.mp4", "Gemini voices + flute")])]
for n, name in ((1, "Wide"), (2, "Her close-up"), (3, "His close-up")):
    body.append(section(f"Shot {n}: {name}", [(f"final/ltx_shot{n}.mp4", "LTX-2.3"), (f"final/s2v_shot{n}.mp4", "Wan S2V"), (f"final/veo_shot{n}.mp4", "Veo 3.1"), (f"final/ltxg_shot{n}.mp4", "LTX, Gemini voice")]))
body.append(section("Rejected LTX takes of his shot (first still, near-profile)", [(f"local/ltx_shot3{s}.mp4", f"take {s or 'a'}") for s in ["", "b", "c", "d", "e"]]))
audio = "".join(f'<li>{p.name}<br><audio controls preload=none src="{p.relative_to(root)}"></audio></li>' for d in ("shotaudio", "shotaudio_g", "audio", "audio/fast") for p in sorted((root / d).glob("*.wav")))
body.append(f"<h2>Audio to check (used in the clips first, then every take)</h2><ul>{audio}</ul>")
body.append('<h2>Stills</h2><div class=row>' + "".join(f'<figure><img src="stills/{s}.png"><figcaption>{s}</figcaption></figure>' for s in ("wide", "her", "him", "him2", "flux_wide", "flux_her", "chroma_him") if (root / f"stills/{s}.png").is_file()) + "</div>")
links = " · ".join(f'<a href="{f}">{f}</a>' for f in ("REPORT.md", "usage.md") if (root / f).is_file())
(root / "index.html").write_text(f"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>Local AI video test</title>
<style>body{{background:#0b0e14;color:#e8e8e8;font:15px system-ui;margin:24px}}.row{{display:flex;flex-wrap:wrap;gap:16px}}figure{{margin:0;width:300px}}video,img{{width:100%;border-radius:8px}}
.none{{aspect-ratio:9/16;border:1px dashed #555;display:grid;place-items:center}}a{{color:#8ab4ff}}ul{{display:flex;flex-wrap:wrap;gap:12px;list-style:none;padding:0}}</style>
<h1>Local AI video test, 2 Jan 2027</h1><p>Nothing here is published. {links}</p>{''.join(body)}""", encoding="utf-8")
print("ok")
