"""Gameplay-first vertical composition (1080x1920) built from creator-accepted source rectangles.

Layout, top to bottom:
* camera panel (only when a camera rectangle was accepted): the camera crop scaled to 1080 wide, height clamped to
  360..720 px; if its natural height is outside that range it is fitted (never stretched) over a blurred copy of itself;
* gameplay view: the accepted gameplay region (default: the whole frame) fitted into the remaining area without
  stretching, over a blurred, enlarged copy of the same region. It sits with a smaller gutter above and a larger gutter
  below, and is kept 320 px shorter than its area so there is always room for the hook (upper gutter) and the captions
  (lower gutter) clear of the camera and the game.

Coordinates in ``spec`` are fractions of the SOURCE frame (see domain.clip_edits.SourceRect). Output positions are
computed here. Nothing is detected at render time: the rectangles are exactly what the creator accepted.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from .common import UPSCALE_SHARPEN_FILTER
from .ffmpeg import round_to_even

OUT_W, OUT_H = 1080, 1920
CAMERA_MIN_H, CAMERA_MAX_H = 360, 720
GUTTER_RESERVE = 320        # px kept free below/above the game view for hook and captions
UPPER_SHARE = 0.30          # share of the free vertical space placed above the game view
BLUR = "gblur=sigma=22:steps=2"


def _px(rect: Optional[Dict[str, float]], width: int, height: int):
    """Normalized rectangle -> even pixel crop (x, y, w, h) inside the frame; the whole frame when None."""
    if rect is None:
        return 0, 0, round_to_even(width), round_to_even(height)
    x, y = int(rect["x"] * width), int(rect["y"] * height)
    w = round_to_even(max(2, min(int(round(rect["w"] * width)), width - x)))
    h = round_to_even(max(2, min(int(round(rect["h"] * height)), height - y)))
    return x, y, w, h


def _fit(w: int, h: int, box_w: int, box_h: int):
    scale = min(box_w / w, box_h / h)
    return round_to_even(max(2, int(w * scale))), round_to_even(max(2, int(h * scale))), scale


def _sharpen(scale: float) -> str:
    return "," + UPSCALE_SHARPEN_FILTER if scale > 1.2 else ""


def build_gameplay_layout(width: int, height: int, spec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    spec = spec or {}
    camera = spec.get("camera")
    cx, cy, cw, ch = _px(camera, width, height) if camera else (0, 0, 0, 0)
    gx, gy, gw, gh = _px(spec.get("gameplay"), width, height)
    graph, plan = [], {"camera_px": None, "gameplay_px": [gx, gy, gw, gh], "source": [width, height]}
    camera_h = 0
    if camera:
        camera_h = max(CAMERA_MIN_H, min(CAMERA_MAX_H, round_to_even(int(OUT_W * ch / cw))))
        plan["camera_px"] = [cx, cy, cw, ch]
    lower_h = OUT_H - camera_h
    fw, fh, scale = _fit(gw, gh, OUT_W, lower_h - GUTTER_RESERVE)
    free = lower_h - fh
    y_off = camera_h + round_to_even(int(free * UPPER_SHARE))
    x_off = (OUT_W - fw) // 2
    labels = ["gbg", "gfg"] + (["cam"] if camera else [])
    graph.append(f"[0:v]split={len(labels)}" + "".join(f"[{name}]" for name in labels))
    graph.append(f"[gbg]crop={gw}:{gh}:{gx}:{gy},scale={OUT_W}:{lower_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={OUT_W}:{lower_h},{BLUR},setsar=1[lowerbg]")
    fg = f"[gfg]crop={gw}:{gh}:{gx}:{gy}"
    hidden = False
    if camera and spec.get("hide_camera_in_gameplay", True):
        ox0, oy0, ox1, oy1 = max(cx, gx), max(cy, gy), min(cx + cw, gx + gw), min(cy + ch, gy + gh)
        if ox1 - ox0 >= 4 and oy1 - oy0 >= 4:
            bx, by, bw, bh = ox0 - gx, oy0 - gy, round_to_even(ox1 - ox0), round_to_even(oy1 - oy0)
            graph.append(f"{fg},split=2[g0][g1]")
            graph.append(f"[g1]crop={bw}:{bh}:{bx}:{by},boxblur=22:2[camblur]")
            graph.append(f"[g0][camblur]overlay={bx}:{by},scale={fw}:{fh}:flags=lanczos{_sharpen(scale)},setsar=1[game]")
            hidden = True
    if not hidden:
        graph.append(f"{fg},scale={fw}:{fh}:flags=lanczos{_sharpen(scale)},setsar=1[game]")
    graph.append(f"[lowerbg][game]overlay={x_off}:{y_off - camera_h}[lower]")
    if camera:
        pw, ph, pscale = _fit(cw, ch, OUT_W, camera_h)
        if (pw, ph) == (OUT_W, camera_h) or abs(pw - OUT_W) <= 2 and abs(ph - camera_h) <= 2:
            graph.append(f"[cam]crop={cw}:{ch}:{cx}:{cy},scale={OUT_W}:{camera_h}:flags=lanczos{_sharpen(OUT_W / cw)},setsar=1[camera]")
            plan["camera_panel"] = {"fit": "fill", "size": [OUT_W, camera_h]}
        else:  # outside the height clamp: fit it, never stretch or crop the subject
            graph.append(f"[cam]crop={cw}:{ch}:{cx}:{cy},split=2[c0][c1]")
            graph.append(f"[c0]scale={OUT_W}:{camera_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={OUT_W}:{camera_h},{BLUR}[cbg]")
            graph.append(f"[c1]scale={pw}:{ph}:flags=lanczos{_sharpen(pscale)},setsar=1[cfg]")
            graph.append(f"[cbg][cfg]overlay=(W-w)/2:(H-h)/2,setsar=1[camera]")
            plan["camera_panel"] = {"fit": "contain", "size": [pw, ph]}
        graph.append(f"[camera][lower]vstack=inputs=2[vout]")
    else:
        graph.append("[lower]null[vout]")
    upper_gutter = (y_off, camera_h)
    lower_start = y_off + fh
    caption_center = lower_start + 0.40 * (OUT_H - lower_start)
    hook_center = camera_h + max(0, y_off - camera_h) / 2 if y_off - camera_h >= 120 else camera_h + 60
    plan.update(game_view_out=[x_off, y_off, fw, fh], camera_height=camera_h, hide_camera_in_gameplay=hidden,
                upper_gutter_px=[camera_h, y_off], lower_gutter_px=[lower_start, OUT_H])
    return {"kind": "gameplay", "video_filter": ";".join(graph), "caption_y": round(min(0.86, caption_center / OUT_H), 4),
            "hook_center_y": round(hook_center / OUT_H, 4), "plan": plan}
