"""1280x720 YouTube thumbnail for a long-form tech video, from spec.json "thumbnail" (no paid calls).
A thumb.html in the spec folder replaces the generated layouts (it may use Inter-Variable.ttf and logos/).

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


SERIES_THUMB_THEMES = {
    "constellations": {
        "bg": "#040714", "tx": "#f8fafc", "accent": "#f5c96b", "muted": "#9ab0d4",
        "card": "rgba(14,22,46,.88)", "border": "#2d4375",
        "decor": "radial-gradient(60% 70% at 78% 35%,rgba(245,201,107,.20),transparent 68%),radial-gradient(50% 60% at 20% 80%,rgba(88,48,148,.24),transparent 70%)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><g stroke='rgba(245,201,107,.35)' stroke-width='2' fill='none'><polyline points='760,110 920,140 840,290 980,340 1140,260 1190,460 950,510 840,290'/></g><g fill='#fff7e0'><circle cx='760' cy='110' r='6'/><circle cx='920' cy='140' r='5'/><circle cx='840' cy='290' r='7'/><circle cx='980' cy='340' r='6'/><circle cx='1140' cy='260' r='5'/><circle cx='1190' cy='460' r='6'/><circle cx='950' cy='510' r='5'/></g></svg>",
    },
    "editorial-paper": {
        "bg": "#f5efe4", "tx": "#18181b", "accent": "#c2410c", "muted": "#57534e",
        "card": "#fffdf8", "border": "#d6cbb8",
        "decor": "linear-gradient(to right,rgba(120,104,80,.10) 1px,transparent 1px),linear-gradient(to bottom,rgba(120,104,80,.10) 1px,transparent 1px)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><circle cx='1060' cy='210' r='160' fill='none' stroke='rgba(194,65,12,.22)' stroke-width='2'/><line x1='860' y1='210' x2='1240' y2='210' stroke='rgba(24,24,27,.12)' stroke-width='1.5'/><line x1='1060' y1='20' x2='1060' y2='400' stroke='rgba(24,24,27,.12)' stroke-width='1.5'/></svg>",
    },
    "white-lab": {
        "bg": "#ffffff", "tx": "#17191e", "accent": "#b83f08", "muted": "#4c5561",
        "card": "#ffffff", "border": "#20242b",
        "decor": "radial-gradient(circle,rgba(36,48,62,.14) 1.5px,transparent 1.7px)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><ellipse cx='1060' cy='220' rx='145' ry='135' fill='none' stroke='rgba(23,79,192,.22)' stroke-width='3' transform='rotate(7 1060 220)'/><path d='M890 234 Q1060 205 1220 210' fill='none' stroke='rgba(184,63,8,.25)' stroke-width='3'/></svg>",
    },
    "circuit-obsidian": {
        "bg": "#090c0e", "tx": "#ecf4f1", "accent": "#10b981", "muted": "#8ea6a0",
        "card": "rgba(16,22,26,.92)", "border": "#24353d",
        "decor": "radial-gradient(55% 65% at 80% 50%,rgba(16,185,129,.18),transparent 70%)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><g stroke='rgba(16,185,129,.32)' stroke-width='3' fill='none'><polyline points='720,130 980,130 1050,200 1240,200'/><polyline points='780,580 1020,580 1090,510 1240,510'/></g><circle cx='980' cy='130' r='7' fill='#34d399'/><circle cx='1090' cy='510' r='7' fill='#fbbf24'/></svg>",
    },
    "blackboard": {
        "bg": "#000000", "tx": "#f5f7fa", "accent": "#ffd84a", "muted": "#aab2bf",
        "card": "#0b0b0d", "border": "#f5f7fa",
        "decor": "radial-gradient(55% 65% at 80% 50%,rgba(123,215,255,.14),transparent 70%)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><g fill='none' stroke='rgba(123,215,255,.35)' stroke-width='4' stroke-linecap='round'><path d='M860 150 Q1030 138 1200 152'/><path d='M880 580 Q1040 592 1190 576'/></g></svg>",
    },
    "chalkboard-studio": {
        "bg": "#0f241d", "tx": "#f5f2e8", "accent": "#fbbf24", "muted": "#a7c4b8",
        "card": "rgba(18,43,35,.92)", "border": "#2e5d4d",
        "decor": "radial-gradient(60% 70% at 75% 45%,rgba(251,191,36,.14),transparent 70%)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><circle cx='1040' cy='460' r='150' fill='none' stroke='rgba(245,242,232,.16)' stroke-width='2' stroke-dasharray='10 8'/></svg>",
    },
    "blueprint": {
        "bg": "#0a1330", "tx": "#f1f5f9", "accent": "#38bdf8", "muted": "#94a3b8",
        "card": "rgba(15,29,68,.92)", "border": "#2a4580",
        "decor": "linear-gradient(to right,rgba(120,160,255,.12) 1px,transparent 1px),linear-gradient(to bottom,rgba(120,160,255,.12) 1px,transparent 1px)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><rect x='840' y='110' width='340' height='260' rx='18' fill='none' stroke='rgba(56,189,248,.32)' stroke-width='2.5'/></svg>",
    },
    "motion": {
        "bg": "#060a16", "tx": "#eef2fb", "accent": "#2dd4bf", "muted": "#9ab0d4",
        "card": "rgba(12,22,41,.92)", "border": "#2d4562",
        "decor": "radial-gradient(60% 70% at 80% 30%,rgba(45,212,191,.18),transparent 68%)",
        "svg": "<svg class='bg-art' viewBox='0 0 1280 720'><circle cx='1030' cy='250' r='140' fill='none' stroke='rgba(45,212,191,.28)' stroke-width='2.5'/></svg>",
    },
}


def series_page(t: dict, theme: str = "constellations") -> str:
    """Theme-matched 1280x720 thumbnail so each series has a distinct visual identity on the channel grid."""
    import html as _html

    if theme not in SERIES_THUMB_THEMES:
        raise ValueError(f"Unknown series thumbnail theme {theme!r}; expected one of {sorted(SERIES_THUMB_THEMES)}")
    pal = SERIES_THUMB_THEMES[theme]
    grid_sz = "background-size:36px 36px;" if theme == "white-lab" else "background-size:48px 48px;" if theme in {"editorial-paper", "blueprint"} else ""
    pill_shadow = "box-shadow:5px 5px 0 #20242b;" if theme == "white-lab" else ""
    kicker = _html.escape(str(t.get("kicker", "")))
    line1 = _html.escape(str(t.get("line1", "")))
    line2 = _html.escape(str(t.get("line2", "")))
    badge = _html.escape(str(t.get("badge", "")))
    metric = _html.escape(str(t.get("metric", "")))
    return f"""<!doctype html><meta charset=utf-8><style>
@font-face{{font-family:Inter;src:url(Inter-Variable.ttf)}}
html,body{{margin:0;width:1280px;height:720px;background:{pal['bg']};color:{pal['tx']};overflow:hidden;font-family:Inter}}
body:before{{content:'';position:absolute;inset:0;background-image:{pal['decor']};{grid_sz}pointer-events:none}}
.bg-art{{position:absolute;inset:0;width:1280px;height:720px;pointer-events:none}}
.kicker{{position:absolute;left:64px;top:54px;font:800 28px DejaVu Sans Mono,monospace;letter-spacing:.18em;color:{pal['accent']};text-transform:uppercase;z-index:2}}
h1{{position:absolute;left:64px;top:118px;margin:0;max-width:880px;font:900 122px/0.96 Inter;letter-spacing:-.025em;z-index:2}}
h1 em{{font-style:normal;color:{pal['accent']}}}
.pill{{position:absolute;left:64px;bottom:56px;padding:18px 30px;border-radius:18px;background:{pal['card']};border:3px solid {pal['border']};font:800 32px DejaVu Sans Mono,monospace;color:{pal['tx']};z-index:2;{pill_shadow}}}
.metric{{position:absolute;right:64px;bottom:56px;padding:18px 30px;border-radius:18px;background:{pal['accent']};color:{pal['bg']};font:900 44px Inter;z-index:2}}
</style>{pal['svg']}<div class="kicker">{kicker}</div><h1>{line1}<br><em>{line2}</em></h1>{f'<div class="pill">{badge}</div>' if badge else ''}{f'<div class="metric">{metric}</div>' if metric else ''}"""


def main() -> int:
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    spec = json.loads((folder / "spec.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(dir=str(Path.home() / "tmp")) as tmp:
        work = Path(tmp)
        shutil.copy(frames.FONT, work / "Inter-Variable.ttf")
        t = spec["thumbnail"]
        if (folder / "thumb.html").is_file():  # a hand-designed thumbnail wins over the generated layouts
            shutil.copytree(ROOT / "assets" / "longform-tech" / "logos", work / "logos")
            html_out = (folder / "thumb.html").read_text(encoding="utf-8")
        elif t.get("style") == "series":
            html_out = series_page(t, theme=spec.get("theme", "constellations"))
        elif t.get("to"):
            shutil.copytree(ROOT / "assets" / "longform-tech" / "logos", work / "logos")
            html_out = logo_page(t)
        else:
            html_out = page(t)
        (work / "thumb.html").write_text(html_out, encoding="utf-8")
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
