"""2.5D depth parallax for painted stills: a depth map per picture, then a virtual camera that dollies so near figures slide against the background.

    depth_for(image_path, cache_path)  -> float32 depth in 0..1 (1 = near), cached as .npy
    render_shot(image, depth, crop, dur, fps, direction, out_mp4)

Model: Depth-Anything-V2-small (Apache-2.0), ONNX quantised, in data/cache/depth/model_quantized.onnx (27 MB; see docs/series-production.md for the
download line). About 4 s per picture on this host, run once per picture and cached. Frames are warped with OpenCV remap and piped to ffmpeg as a
silent intermediate clip; captions are added later by the main filter graph.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / "data/cache/depth/model_quantized.onnx"
OUT_W, OUT_H = 1080, 1920
BIG_W, BIG_H = 1188, 2112          # 10% margin around the output frame, as in the classic renderer
# Displacements are specified at the 1080 x 1920 output resolution.
WATER_DISPLACEMENT = 2.0
WATER_SPARKLE = 0.04
FIGURE_BREATHING = 0.0035
FIGURE_SWAY = 1.2
LIGHT_FLICKER = 0.06
FILM_BREATHING = 0.015
_session = None


def model_available() -> bool:
    return MODEL.is_file()


def _get_session():
    global _session
    if _session is None:
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        _session = ort.InferenceSession(str(MODEL), sess_options=options, providers=["CPUExecutionProvider"])
    return _session


def depth_for(image_path: Path, cache_path: Path) -> np.ndarray:
    """Depth map of a picture, 0..1 with 1 nearest, at the picture's own size. Cached so a rerun costs nothing."""
    if cache_path.is_file():
        return np.load(cache_path).astype(np.float32)
    img = cv2.imread(str(image_path))[:, :, ::-1]
    h, w = img.shape[:2]
    scale = 518 / min(h, w)
    nh, nw = int(round(h * scale / 14)) * 14, int(round(w * scale / 14)) * 14
    x = cv2.resize(img, (nw, nh), interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255.0
    x = (x - np.array([.485, .456, .406], dtype=np.float32)) / np.array([.229, .224, .225], dtype=np.float32)
    session = _get_session()
    d = session.run(None, {session.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0]
    d = (d - d.min()) / (d.max() - d.min() + 1e-8)
    d = cv2.resize(d, (w, h), interpolation=cv2.INTER_CUBIC).astype(np.float32)
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    np.save(cache_path, d.astype(np.float16))
    return d


def _prepare(image: np.ndarray, depth: np.ndarray, crop):
    """Centre 9:16 crop, then the shot's window, scaled to the big canvas."""
    h, w = image.shape[:2]
    cw = min(w, int(h * 9 / 16)); ch = min(h, int(w * 16 / 9))
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    image, depth = image[y0:y0 + ch, x0:x0 + cw], depth[y0:y0 + ch, x0:x0 + cw]
    fx, fy, size = crop
    ww, hh = int(cw * size), int(ch * size)
    xx, yy = int(cw * fx), int(ch * fy)
    image, depth = image[yy:yy + hh, xx:xx + ww], depth[yy:yy + hh, xx:xx + ww]
    big = cv2.resize(image, (BIG_W, BIG_H), interpolation=cv2.INTER_LANCZOS4)
    dep = cv2.resize(depth, (BIG_W, BIG_H), interpolation=cv2.INTER_LINEAR)
    dep = cv2.GaussianBlur(dep, (0, 0), 4)            # soften depth edges so foreground does not tear
    return big, dep



def water_mask(image: np.ndarray, depth: np.ndarray) -> np.ndarray:
    """Soft candidate mask, based on RGB colour and low position or depth."""
    hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
    h, w = depth.shape
    colour = ((hsv[..., 0] >= 80) & (hsv[..., 0] <= 125) &
              (hsv[..., 1] >= 45) & (hsv[..., 1] <= 235))
    low = (np.arange(h)[:, None] >= h * 0.55) | (depth < 0.35)
    mask = (colour & low).astype(np.float32)
    return cv2.GaussianBlur(mask, (0, 0), max(1.0, min(h, w) * 0.008))


def _ambient_masks(image: np.ndarray, depth: np.ndarray):
    water = water_mask(image, depth)
    near = (depth > np.percentile(depth, 65)).astype(np.float32)
    near = cv2.GaussianBlur(near, (0, 0), max(1.0, min(depth.shape) * 0.012))
    hsv = cv2.cvtColor(image, cv2.COLOR_RGB2HSV)
    warm = ((hsv[..., 0] <= 30) & (hsv[..., 1] >= 45) & (hsv[..., 2] >= 220)).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(warm, 8)
    light = np.zeros(depth.shape, np.float32)
    for i in range(1, count):
        if stats[i, cv2.CC_STAT_AREA] <= depth.size * 0.02:
            light[labels == i] = 1
    light = cv2.GaussianBlur(light, (0, 0), max(1.0, min(depth.shape) * 0.006))
    ys = np.where(near > 0.5)[0]
    base = float(ys.max()) if ys.size else float(depth.shape[0])
    return water, near, light, base


def _ambient_frame(frame, water, near, light, base, t, shot_index, u, v):
    phase = 2 * np.pi * t
    wave = (np.sin(u * (2 * np.pi / max(1, OUT_W * .17)) + v * .015 - phase * .22) +
            np.sin(u * (2 * np.pi / max(1, OUT_W * .31)) - v * .009 + phase * .13)) * .5
    sway = FIGURE_SWAY * np.sin(phase / 5.0)
    breath = FIGURE_BREATHING * np.sin(phase / 5.0)
    mx = u + water * WATER_DISPLACEMENT * wave + near * sway
    my = v + near * (base - v) * breath
    moved = cv2.remap(frame, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
    # A fixed sum of slow oscillators gives a smooth, shot-specific flicker.
    rng = np.random.default_rng(shot_index)
    phases = rng.uniform(0, 2 * np.pi, 3)
    flicker = sum(np.sin(phase * f + p) for f, p in zip((.73, 1.17, 1.91), phases)) / 3
    sparkle = WATER_SPARKLE * wave * np.sin(phase * .18 + v * .025)
    gain = 1 + FILM_BREATHING * np.sin(phase / 7.0) + water * sparkle + light * LIGHT_FLICKER * flicker
    return np.clip(moved.astype(np.float32) * gain[..., None], 0, 255).astype(np.uint8)

def frames(image: np.ndarray, depth: np.ndarray, crop, count: int, direction: int = 1, zoom_in: bool = True, amplitude: float = 34.0, *, ambient: bool = False, fps: float = 24, shot_index: int = 0):
    """Yield `count` RGB frames (OUT_H, OUT_W, 3). Near pixels move more than far ones; the camera also pushes in (or out) by 7%."""
    big, dep = _prepare(image, depth, crop)
    u, v = np.meshgrid(np.arange(OUT_W, dtype=np.float32), np.arange(OUT_H, dtype=np.float32))
    k = BIG_W / OUT_W
    if ambient:
        water, near, light, base = _ambient_masks(big, dep)
    for i in range(count):
        t = i / max(1, count - 1)
        e = t * t * (3 - 2 * t)                       # smoothstep ease
        z = 1.0 + 0.07 * (e if zoom_in else 1 - e)
        sx = BIG_W / 2 + (u - OUT_W / 2) * k / z
        sy = BIG_H / 2 + (v - OUT_H / 2) * k / z
        d = cv2.remap(dep, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        shift = direction * amplitude * (e - 0.5) * 2 * (d - 0.45)
        frame = cv2.remap(big, sx + shift, sy + 0.25 * shift, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        if ambient:
            water_view = cv2.remap(water, sx + shift, sy + 0.25 * shift, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            near_view = cv2.remap(near, sx + shift, sy + 0.25 * shift, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            light_view = cv2.remap(light, sx + shift, sy + 0.25 * shift, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            base_view = OUT_H / 2 + (base - BIG_H / 2) * z / k
            frame = _ambient_frame(frame, water_view, near_view, light_view, base_view, i / fps, shot_index, u, v)
        yield frame


def render_shot(image_path: Path, depth: np.ndarray, crop, dur: float, fps: int, direction: int, zoom_in: bool, out_mp4: Path, *, ambient: bool = False, shot_index: int = 0) -> None:
    image = cv2.imread(str(image_path))[:, :, ::-1]
    count = max(2, int(round(dur * fps)) + 2)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(['nice', '-n', '10', 'ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{OUT_W}x{OUT_H}', '-r', str(fps),
                             '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-pix_fmt', 'yuv420p', str(out_mp4)], stdin=subprocess.PIPE)
    try:
        for frame in frames(image, depth, crop, count, direction, zoom_in, ambient=ambient, fps=fps, shot_index=shot_index):
            proc.stdin.write(np.ascontiguousarray(frame).tobytes())
    finally:
        proc.stdin.close()
        code = proc.wait()
    if code:
        raise RuntimeError(f'ffmpeg failed encoding {out_mp4.name} (exit {code})')
