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


def frames(image: np.ndarray, depth: np.ndarray, crop, count: int, direction: int = 1, zoom_in: bool = True, amplitude: float = 34.0):
    """Yield `count` RGB frames (OUT_H, OUT_W, 3). Near pixels move more than far ones; the camera also pushes in (or out) by 7%."""
    big, dep = _prepare(image, depth, crop)
    u, v = np.meshgrid(np.arange(OUT_W, dtype=np.float32), np.arange(OUT_H, dtype=np.float32))
    k = BIG_W / OUT_W
    for i in range(count):
        t = i / max(1, count - 1)
        e = t * t * (3 - 2 * t)                       # smoothstep ease
        z = 1.0 + 0.07 * (e if zoom_in else 1 - e)
        sx = BIG_W / 2 + (u - OUT_W / 2) * k / z
        sy = BIG_H / 2 + (v - OUT_H / 2) * k / z
        d = cv2.remap(dep, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        shift = direction * amplitude * (e - 0.5) * 2 * (d - 0.45)
        frame = cv2.remap(big, sx + shift, sy + 0.25 * shift, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        yield frame


def render_shot(image_path: Path, depth: np.ndarray, crop, dur: float, fps: int, direction: int, zoom_in: bool, out_mp4: Path) -> None:
    image = cv2.imread(str(image_path))[:, :, ::-1]
    count = max(2, int(round(dur * fps)) + 2)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(['nice', '-n', '10', 'ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-s', f'{OUT_W}x{OUT_H}', '-r', str(fps),
                             '-i', '-', '-an', '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '14', '-pix_fmt', 'yuv420p', str(out_mp4)], stdin=subprocess.PIPE)
    try:
        for frame in frames(image, depth, crop, count, direction, zoom_in):
            proc.stdin.write(np.ascontiguousarray(frame).tobytes())
    finally:
        proc.stdin.close()
        code = proc.wait()
    if code:
        raise RuntimeError(f'ffmpeg failed encoding {out_mp4.name} (exit {code})')
