"""1280x720 YouTube thumbnail for a long-form tech video, from spec.json "thumbnail" (no paid calls).

Usage: PYTHONPATH=src .venv-benchmark/bin/python scripts/longform_tech/thumbnail.py <spec folder> <out.png>
spec.json "thumbnail": {"line1": "WHY DID", "line2": "IT FAIL?", "amount": "₹4,999", "spans": [["gateway", 0.95, "blu"], ...]}
Layout: failed-payment phone left, a trace waterfall right with the failing span in red, two-line headline. Black background.
With "logos" ({"line1","line2","from":slug,"to":[slug,...],"stamp":"18×?"}): blueprint grid, the "from" logo pointing at the "to" logos.
"""
import json
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tubeforge.rendering.tech import frames  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
COLORS = {"blu": "#6aa8ff", "red": "#ff5b6e", "grn": "#4ade80", "amb": "#fbbf24"}


def page(t: dict) -> str:
    rows = "".join(
        f'<div class="r"><span>{name}</span><div class="t"><i style="left:{start*100:.0f}%;width:{width*100:.0f}%;background:{COLORS[c]}"></i></div></div>'
        for name, start, width, c in t["spans"])
    return f"""<!doctype html><meta charset=utf-8><style>
@font-face{{font-family:Inter;src:url(Inter-Variable.ttf)}}
html,body{{margin:0;width:1280px;height:720px;background:#000;overflow:hidden;font-family:Inter}}
body:before{{content:'';position:absolute;inset:0;background:radial-gradient(60% 70% at 72% 60%,rgba(255,91,110,.16),transparent 70%)}}
.ph{{position:absolute;left:70px;top:150px;width:270px;height:520px;border-radius:40px;background:#0b0e15;border:8px solid #232a3a;box-shadow:0 30px 90px #000;transform:rotate(-6deg)}}
.ph .x{{position:absolute;top:150px;left:50%;width:120px;height:120px;margin-left:-60px;border-radius:50%;border:6px solid #ff5b6e;color:#ff5b6e;font:800 80px/108px Inter;text-align:center}}
.ph .a{{position:absolute;top:60px;width:100%;text-align:center;color:#fff;font:800 46px Inter}}
.ph .f{{position:absolute;top:300px;width:100%;text-align:center;color:#ff5b6e;font:800 34px Inter}}
h1{{position:absolute;left:400px;top:30px;margin:0;color:#fff;font:900 124px/0.98 Inter;letter-spacing:-.015em}}
h1 em{{font-style:normal;color:#ff5b6e}}
.wf{{position:absolute;left:410px;top:340px;width:800px;padding:26px 30px;border-radius:22px;background:#0b0f18;border:3px solid #2d3650}}
.r{{display:flex;align-items:center;gap:20px;margin:12px 0}} .r span{{width:190px;color:#c9d2e6;font:700 26px DejaVu Sans Mono,monospace}}
.t{{position:relative;flex:1;height:34px}} .t i{{position:absolute;top:0;height:34px;border-radius:8px}}
.tag{{position:absolute;right:40px;top:300px;color:#4fe3d0;font:800 24px DejaVu Sans Mono,monospace;letter-spacing:.2em}}
</style><div class="ph"><div class="a">{t['amount']}</div><div class="x">✕</div><div class="f">Payment failed</div></div>
<h1>{t['line1']}<br><em>{t['line2']}</em></h1><div class="tag">PROTOTECH</div><div class="wf">{rows}</div>"""


def logo_page(t: dict) -> str:
    tos = "".join(f'<div class="to"><img src="logos/{s}.svg"></div>' for s in t["to"])
    return f"""<!doctype html><meta charset=utf-8><style>
@font-face{{font-family:Inter;src:url(Inter-Variable.ttf)}}
html,body{{margin:0;width:1280px;height:720px;overflow:hidden;font-family:Inter;background:#0a1330}}
body:before{{content:'';position:absolute;inset:0;background-image:linear-gradient(rgba(120,160,255,.13) 2px,transparent 2px),linear-gradient(90deg,rgba(120,160,255,.13) 2px,transparent 2px),linear-gradient(rgba(120,160,255,.06) 1px,transparent 1px),linear-gradient(90deg,rgba(120,160,255,.06) 1px,transparent 1px);background-size:160px 160px,160px 160px,32px 32px,32px 32px}}
body:after{{content:'';position:absolute;inset:0;background:radial-gradient(55% 70% at 78% 55%,rgba(255,45,32,.22),transparent 70%)}}
h1{{position:absolute;left:56px;top:40px;margin:0;color:#fff;font:900 128px/0.95 Inter;letter-spacing:-.02em;z-index:2;text-shadow:0 8px 30px #000}}
h1 em{{font-style:normal;color:#FF2D20}}
.from{{position:absolute;left:80px;top:360px;width:270px;height:270px;border-radius:44px;background:#13204a;border:4px solid #3a4f8f;display:flex;align-items:center;justify-content:center;box-shadow:0 20px 60px #000;z-index:2}}
.from img{{width:180px;height:180px}}
.arrow{{position:absolute;left:380px;top:455px;width:260px;height:80px;z-index:2}}
.tos{{position:absolute;left:660px;top:300px;display:flex;flex-direction:column;gap:34px;z-index:2}}
.to{{width:210px;height:170px;border-radius:36px;background:#13204a;border:4px solid #3a4f8f;display:flex;align-items:center;justify-content:center;box-shadow:0 20px 60px #000}}
.to img{{width:150px;height:130px;object-fit:contain}}
.stamp{{position:absolute;right:60px;top:330px;transform:rotate(-8deg);border:10px solid #FF2D20;color:#FF2D20;font:900 150px/1 Inter;padding:18px 34px;border-radius:24px;z-index:2;background:rgba(10,19,48,.6)}}
.tag{{position:absolute;right:56px;bottom:36px;color:#9aa8cc;font:800 26px DejaVu Sans Mono,monospace;letter-spacing:.2em;z-index:2}}
</style><h1>{t['line1']}<br><em>{t['line2']}</em></h1><div class="from"><img src="logos/{t['from']}.svg"></div>
<svg class="arrow" viewBox="0 0 260 80"><path d="M8 40 C 80 10, 160 70, 230 40" fill="none" stroke="#FF2D20" stroke-width="12" stroke-linecap="round"/><path d="M205 18 L 240 40 L 205 62" fill="none" stroke="#FF2D20" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/></svg>
<div class="tos">{tos}</div>{f'<div class="stamp">{t["stamp"]}</div>' if t.get("stamp") else ''}<div class="tag">PROTOTECH</div>"""


def main() -> int:
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(dir=str(Path.home() / "tmp")) as tmp:
        work = Path(tmp)
        shutil.copy(frames.FONT, work / "Inter-Variable.ttf")
        t = spec["thumbnail"]
        if t.get("to"):
            shutil.copytree(ROOT / "assets" / "longform-tech" / "logos", work / "logos")
        (work / "thumb.html").write_text(logo_page(t) if t.get("to") else page(t), encoding="utf-8")
        with sync_playwright() as p:
            exe = shutil.which("chromium") or shutil.which("chromium-browser") or shutil.which("google-chrome")
            browser = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
            tab = browser.new_page(viewport={"width": 1280, "height": 720})
            tab.goto((work / "thumb.html").as_uri())
            tab.evaluate("document.fonts.ready")
            out.parent.mkdir(parents=True, exist_ok=True)
            tab.screenshot(path=str(out))
            browser.close()
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
