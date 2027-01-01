"""Chromium frame renderer for tech Shorts (the picture only; voice, mix, master and mux come from ``tubeforge.media``).

A scenes page exposes ``window.setT(seconds)`` and reads ``window.TL`` (the timeline). One browser at a time, with a unique profile
folder that is removed afterwards (AGENTS.md, process hygiene).
"""
from __future__ import annotations

import hashlib
import json
import html
import shutil
import subprocess
from pathlib import Path

FPS, WIDTH, HEIGHT = 30, 1080, 1920
FONT = Path(__file__).resolve().parents[1] / "shorts" / "fonts" / "Inter-Variable.ttf"
CHROMIUM = "/usr/bin/chromium"


def stage_page(page: Path, work: Path, name: str, tokens: dict[str, str] | None = None) -> Path:
    """Copy a page and the font next to the generated art, so relative ``art/..`` and font URLs resolve.

    ``tokens`` fills ``{{NAME}}`` placeholders (the channel brand and topic label); values are HTML-escaped.
    """
    work.mkdir(parents=True, exist_ok=True)
    shutil.copy(FONT, work / "Inter-Variable.ttf")
    target = work / name
    text = page.read_text(encoding="utf-8")
    for key, value in (tokens or {}).items():
        text = text.replace("{{" + key + "}}", html.escape(value, quote=True))
    target.write_text(text, encoding="utf-8")
    return target


def _browser(playwright, profile: Path, width: int, height: int, executable: str):
    return playwright.chromium.launch_persistent_context(
        str(profile), executable_path=executable, args=["--no-sandbox", "--disable-gpu"], viewport={"width": width, "height": height})


def render_frames(page: Path, timeline: dict, out_mp4: Path, *, ffmpeg: str = "ffmpeg", executable: str = CHROMIUM, cancelled=lambda: False,
                  width: int = WIDTH, height: int = HEIGHT, crf: int = 17, start: float = 0.0, end: float | None = None, log=None) -> int:
    """Draw every frame of the timeline (or of ``start``..``end``) and encode them (silent H.264). Returns the frame count.

    ``width``/``height`` default to the 9:16 Short; the long-form kit passes 1920x1080 (native landscape, never a stretched portrait)."""
    from playwright.sync_api import sync_playwright
    first = int(start * FPS)
    count = int((timeline["total"] if end is None else end) * FPS) - first
    profile = out_mp4.parent / "chrome-techshort-profile"
    encoder = subprocess.Popen([ffmpeg, "-y", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS), "-c:v", "mjpeg", "-i", "-",
                                "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-pix_fmt", "yuv420p", "-r", str(FPS), str(out_mp4)], stdin=subprocess.PIPE)
    try:
        with sync_playwright() as p:
            browser = _browser(p, profile, width, height, executable)
            try:
                tab = browser.new_page()
                tab.goto(page.resolve().as_uri())
                tab.evaluate("document.fonts.ready")
                tab.evaluate(f"window.TL={json.dumps(timeline)}")
                if tab.evaluate("typeof window.ready") == "function":
                    tab.evaluate("window.ready()")
                for frame in range(first, first + count):
                    if cancelled():
                        raise RuntimeError("render cancelled")
                    tab.evaluate(f"setT({frame / FPS})")
                    encoder.stdin.write(tab.screenshot(type="jpeg", quality=93))
                    if log and frame % (FPS * 60) == 0:
                        log(f"frame {frame} ({frame / FPS / 60:.1f} min)")
            finally:
                browser.close()
    finally:
        encoder.stdin.close()
        encoder.wait()
        shutil.rmtree(profile, ignore_errors=True)
    if encoder.returncode:
        raise RuntimeError("ffmpeg could not encode the frames")
    return count


def render_frames_resumable(page: Path, timeline: dict, out_mp4: Path, *, segment: float = 120.0, ffmpeg: str = "ffmpeg", log=None, **kwargs) -> int:
    """``render_frames`` in whole-second segments kept under ``segments/``: a crash or reboot costs one segment, and a rerun skips the
    finished ones. A segment is written as ``.part`` and renamed only when encoded. The segments are joined losslessly (each starts on a keyframe)."""
    segments = out_mp4.parent / "segments"
    segments.mkdir(exist_ok=True)
    total = timeline["total"]
    # a finished segment is only good for the same timeline, page and picture settings; anything else is rendered again
    drawn = hashlib.sha256(json.dumps([timeline, segment, {k: v for k, v in kwargs.items() if isinstance(v, (int, float, str))}], sort_keys=True).encode())
    sources = [page, *sorted(page.parent.glob("*.js")), *sorted(page.parent.glob("*.ttf"))]
    for asset_dir in ("art", "fonts", "logos", "shots"):
        sources.extend(sorted(p for p in (page.parent / asset_dir).rglob("*") if p.is_file()))
    for source in sources:
        drawn.update(str(source.relative_to(page.parent)).encode())
        with source.open("rb") as asset:
            for chunk in iter(lambda: asset.read(1024 * 1024), b""):
                drawn.update(chunk)
    folder = segments / drawn.hexdigest()
    folder.mkdir(exist_ok=True)
    bounds = [float(b) for b in range(0, int(total), int(segment))] + [total]
    parts, frames_done = [], 0
    for k, (a, b) in enumerate(zip(bounds, bounds[1:])):
        done = folder / f"seg_{k:03d}.mp4"
        if not done.is_file():
            tmp = folder / f"seg_{k:03d}.part.mp4"
            render_frames(page, timeline, tmp, ffmpeg=ffmpeg, start=a, end=b, log=log, **kwargs)
            tmp.rename(done)
            if log:
                log(f"segment {k + 1}/{len(bounds) - 1} done ({b / 60:.1f} min)")
        frames_done += int(b * FPS) - int(a * FPS)
        parts.append(done)
    listing = folder / "concat.txt"
    listing.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    joined = out_mp4.with_suffix(".part.mp4")
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(joined)], check=True)
    joined.replace(out_mp4)
    return frames_done


def render_stills(page: Path, timeline: dict, folder: Path, *, offset: float | None = 5.0, executable: str = CHROMIUM,
                  width: int = WIDTH, height: int = HEIGHT) -> list[Path]:
    """One picture per scene at ``offset`` seconds into it, or at 85% of it when ``offset`` is None (the cheap check before the long render)."""
    from playwright.sync_api import sync_playwright
    folder.mkdir(parents=True, exist_ok=True)
    profile = folder / "chrome-techshort-stills-profile"
    paths = []
    try:
        with sync_playwright() as p:
            browser = _browser(p, profile, width, height, executable)
            try:
                tab = browser.new_page()
                tab.goto(page.resolve().as_uri())
                tab.evaluate("document.fonts.ready")
                tab.evaluate(f"window.TL={json.dumps(timeline)}")
                if tab.evaluate("typeof window.ready") == "function":
                    tab.evaluate("window.ready()")
                for index, scene in enumerate(timeline["scenes"], 1):
                    at = scene["a"] + 0.85 * (scene["b"] - scene["a"]) if offset is None else min(scene["b"] - 0.2, scene["a"] + offset)
                    tab.evaluate(f"setT({at})")
                    path = folder / f"s{index:03d}.png"
                    tab.screenshot(path=str(path))
                    paths.append(path)
            finally:
                browser.close()
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return paths


_AUDIT = """(scene) => {
  const sc=[...document.querySelectorAll('.scene')].find(n=>n.style.visibility==='visible'&&+n.style.opacity>.5);
  if(!sc)return ['nothing is drawn'];
  const out=[], box=e=>e.getBoundingClientRect(), all=q=>[...sc.querySelectorAll(q)];
  if(all('.h1,.h2,.sub,.bi,.row,.step-row,.pi,.chat-window,.chip,.win,.cmp .col,table,foreignObject,svg text,.quotation')
       .some(e=>{const r=box(e);return r.width&&r.width<1900&&(r.right>1922||r.left<-2||r.bottom>1042||r.top<58)}))out.push('something is drawn outside the frame');
  if(all('.chat-messages,.win .code').some(e=>e.scrollWidth>e.clientWidth+4))out.push('text is cut off sideways');
  const nodes=all('svg g>path:first-child').map(box).filter(r=>r.width>80&&r.height>60);
  if(nodes.some((a,i)=>nodes.slice(i+1).some(b=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>6&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>6)))
    out.push('diagram boxes overlap');
  const board=sc.querySelector('.board');
  if(board&&all('.lab').some(e=>box(e).right>box(board).right||box(e).left<box(board).left))out.push('a picture label is clipped');
  for(const table of all('table')){const rows=[...table.rows];if(rows.length<2||!rows[0].querySelector('.th'))continue;
    const head=[...rows[0].cells], body=[...rows[1].cells];
    if(head.length!==body.length||head.some((c,i)=>Math.abs(box(c).left-box(body[i]).left)>2))out.push('table headings do not sit over their columns')}
  if(scene.kind==='chat'){const want={you:'You',ai:'AI',infra:'Infra team'};const got=all('.chat-msg .speaker').map(e=>e.textContent);
    scene.p.msgs.forEach((m,i)=>{if(got[i]!==want[m.who])out.push(`chat speaker "${m.who}" is labelled "${got[i]}"`)})}
  if(scene.kind==='endscreen'){const yt=scene.yt, z=yt.zone, slots=all('[data-yt-slot]').map(e=>[e.dataset.ytSlot,box(e)]);
    const count=k=>slots.filter(s=>s[0]===k).length;
    if(count('video')!==2||count('subscribe')!==1)out.push('end screen needs two video slots and one subscribe slot');
    const near=(a,b,gap)=>Math.min(a.right,b.right)-Math.max(a.left,b.left)>-gap&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>-gap;
    slots.forEach(([k,r],i)=>{const [w,h]=yt[k];
      if(r.left<z.left-.5||r.right>z.right+.5||r.top<z.top-.5||r.bottom>z.bottom+.5)out.push(`${k} slot leaves YouTube's safe zone`);
      if(Math.abs(r.width-w)>4||Math.abs(r.height-h)>4)out.push(`${k} slot is ${Math.round(r.width)}x${Math.round(r.height)}, YouTube's is ${w}x${h}`);
      if(slots.slice(i+1).some(o=>near(r,o[1],yt.gap)))out.push('end-screen slots overlap or nearly touch');
      if(all('[data-end-text]').some(e=>near(r,box(e),0)))out.push(`${k} slot covers the end-screen text`)})}
  return out;
}"""


def audit_scenes(page: Path, timeline: dict, profile_dir: Path, *, executable: str = CHROMIUM, width: int = WIDTH, height: int = HEIGHT) -> list[str]:
    """Look at every scene as drawn (90% in) and list layout faults. Part of the gate before the long render."""
    from playwright.sync_api import sync_playwright
    profile = profile_dir / "chrome-techshort-audit-profile"
    problems: list[str] = []
    try:
        with sync_playwright() as p:
            browser = _browser(p, profile, width, height, executable)
            try:
                tab = browser.new_page()
                tab.on("pageerror", lambda e: problems.append(f"page error: {e}"))
                tab.goto(page.resolve().as_uri())
                tab.evaluate("document.fonts.ready")
                tab.evaluate(f"window.TL={json.dumps(timeline)}")
                if tab.evaluate("typeof window.ready") == "function":
                    tab.evaluate("window.ready()")
                for scene in timeline["scenes"]:
                    tab.evaluate(f"setT({scene['a'] + 0.9 * (scene['b'] - scene['a'])})")
                    checked = scene
                    if scene["kind"] == "endscreen":
                        from tubeforge.pipeline import longform_tech as lf
                        checked = {**scene, "yt": {"zone": lf.YT_SAFE_ZONE, "video": lf.YT_VIDEO_SLOT, "subscribe": lf.YT_SUBSCRIBE_SLOT, "gap": lf.YT_SLOT_GAP}}
                    problems += [f"{scene.get('ch', '')} @{scene['kind']}: {fault}" for fault in tab.evaluate(_AUDIT, checked)]
            finally:
                browser.close()
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return problems


def render_thumbnails(page: Path, out_dir: Path, *, executable: str = CHROMIUM) -> tuple[Path, Path]:
    """``thumbnail.png`` (1080x1920) and ``thumbnail_16x9.png`` (1280x720; the page switches layout on ``#land``)."""
    from playwright.sync_api import sync_playwright
    profile = out_dir / "chrome-techshort-thumb-profile"
    try:
        with sync_playwright() as p:
            browser = _browser(p, profile, WIDTH, HEIGHT, executable)
            try:
                tab = browser.new_page()
                tab.goto(page.resolve().as_uri())
                tab.evaluate("document.fonts.ready")
                tab.wait_for_timeout(300)
                tab.screenshot(path=str(out_dir / "thumbnail.png"))
                tab.set_viewport_size({"width": 1280, "height": 720})
                tab.goto(page.resolve().as_uri() + "#land")
                tab.reload()
                tab.evaluate("document.fonts.ready")
                tab.wait_for_timeout(300)
                tab.screenshot(path=str(out_dir / "thumbnail_16x9.png"))
            finally:
                browser.close()
    finally:
        shutil.rmtree(profile, ignore_errors=True)
    return out_dir / "thumbnail.png", out_dir / "thumbnail_16x9.png"


def contact_sheet(stills: list[Path], target: Path, *, ffmpeg: str = "ffmpeg", columns: int = 5, width: int = 360) -> Path:
    rows = -(-len(stills) // columns)
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-pattern_type", "glob", "-i", str(stills[0].parent / "s*.png"),
                    "-vf", f"scale={width}:-1,tile={columns}x{rows}", str(target)], check=True)
    return target
