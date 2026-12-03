"""Turn generated pose sheets (flat #00FF00 background) into a cast library: keyed, despilled, 2x upscaled cut-outs plus a manifest.

Pure numpy/OpenCV/Pillow, no model call. The sheets are the only paid step; this runs locally and can be repeated.
"""
from __future__ import annotations

import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image

GRID = (3, 2)   # columns, rows of a pose sheet
# sheet name -> cells left to right, top to bottom: (character, pose, faces) where faces is the way the figure looks in the sheet
SHEETS: dict[str, list[tuple[str, str, str]]] = {
    "sheet-hanuman": [("hanuman", "stand", "front"), ("hanuman", "point", "left"), ("hanuman", "kneel", "left"),
                      ("hanuman", "crouch_lift", "front"), ("hanuman", "raise_mountain", "left"), ("hanuman", "fly_mountain", "left")],
    "sheet-rama-lakshmana": [("rama", "stand", "left"), ("lakshmana", "stand", "front"), ("rama", "lie", "front"),
                             ("lakshmana", "lie", "front"), ("rama", "kneel", "left"), ("lakshmana", "kneel", "left")],
    "sheet-jambavan": [("jambavan", "stand", "front"), ("jambavan", "point", "left"), ("jambavan", "kneel", "left"),
                       ("jambavan", "lie", "front"), ("vanara", "stand", "front"), ("vanara", "lie", "front")],
}
# background panel sheets: file -> keys left to right (4 vertical panels each)
BACKGROUNDS: dict[str, list[str]] = {
    "sheet-backgrounds-1": ["fort-night", "field-night", "road-dawn", "hill-dawn"],
    "sheet-backgrounds": ["field-dawn", "hill-night", "road-night", "hill-day"],
}
UPSCALE = 2


def key_sheet(image: np.ndarray) -> np.ndarray:
    """RGBA from an RGB sheet on a flat key colour: soft alpha by distance from the measured background, green fringe pulled in."""
    rgb = image.astype(np.float32)
    corners = np.concatenate([rgb[:20, :20].reshape(-1, 3), rgb[-20:, -20:].reshape(-1, 3), rgb[:20, -20:].reshape(-1, 3), rgb[-20:, :20].reshape(-1, 3)])
    background = np.median(corners, axis=0)
    distance = np.sqrt(((rgb - background) ** 2).sum(-1))
    alpha = np.clip((distance - 55) / 70.0, 0, 1)
    edge = (alpha > 0) & (alpha < 1)
    cap = np.maximum(rgb[..., 0], rgb[..., 2])
    rgb[..., 1] = np.where(edge, np.minimum(rgb[..., 1], cap + 10), rgb[..., 1])
    return np.dstack([rgb, alpha * 255]).clip(0, 255).astype(np.uint8)


def split_cells(rgba: np.ndarray, count: int, grid: tuple[int, int] = GRID) -> list[np.ndarray]:
    """One RGBA array per cell, cut by connected shapes (so a bow or fist crossing a cell line stays whole), cropped to its content."""
    height, width = rgba.shape[:2]
    solid = (rgba[..., 3] > 127).astype(np.uint8)
    solid = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, np.ones((7, 7), np.uint8))
    total, labels, stats, centroids = cv2.connectedComponentsWithStats(solid, connectivity=8)
    cols, rows = grid
    owner = [np.zeros((height, width), bool) for _ in range(count)]
    for index in range(1, total):
        if stats[index, cv2.CC_STAT_AREA] < 400:
            continue
        cx, cy = centroids[index]
        cell = min(rows - 1, int(cy // (height / rows))) * cols + min(cols - 1, int(cx // (width / cols)))
        if cell < count:
            owner[cell] |= labels == index
    cells = []
    for mask in owner:
        if not mask.any():
            raise ValueError("a pose cell is empty: the sheet does not match the expected grid")
        grown = cv2.dilate(mask.astype(np.uint8), np.ones((9, 9), np.uint8)).astype(bool)
        cut = rgba.copy()
        cut[..., 3] = np.where(grown, cut[..., 3], 0)
        ys, xs = np.nonzero(cut[..., 3] > 8)
        cells.append(cut[ys.min():ys.max() + 1, xs.min():xs.max() + 1])
    return cells


def strip_mountain(rgba: np.ndarray) -> np.ndarray:
    """The same figure without the peak it carries: rock and foliage are the pixels where green is not below red; skin, cloth and gold are."""
    red, green = rgba[..., 0].astype(int), rgba[..., 1].astype(int)
    # only the solid interior counts: the anti-aliased outline of any figure is green-tinted by the key and must not be mistaken for rock
    interior = cv2.erode((rgba[..., 3] > 250).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    rock = ((green + 6 >= red) & interior).astype(np.uint8)
    total, labels, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(rock, np.ones((5, 5), np.uint8)), connectivity=8)
    if total < 2:
        return rgba
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    gone = cv2.dilate((labels == biggest).astype(np.uint8), np.ones((11, 11), np.uint8)).astype(bool)
    out = rgba.copy()
    out[..., 3] = np.where(gone, 0, out[..., 3])
    # drop leftover specks
    total, labels, stats, _ = cv2.connectedComponentsWithStats((out[..., 3] > 127).astype(np.uint8), connectivity=8)
    keep = {i for i in range(1, total) if stats[i, cv2.CC_STAT_AREA] > 0.02 * stats[1:, cv2.CC_STAT_AREA].max()}
    out[..., 3] = np.where(np.isin(labels, list(keep)), out[..., 3], 0)
    ys, xs = np.nonzero(out[..., 3] > 8)
    return out[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _save(rgba: np.ndarray, path: Path) -> tuple[int, int]:
    big = cv2.resize(rgba, (rgba.shape[1] * UPSCALE, rgba.shape[0] * UPSCALE), interpolation=cv2.INTER_LANCZOS4)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(big, "RGBA").save(path)
    return big.shape[1], big.shape[0]


def build(raw: Path, library: Path, extra_backgrounds: dict[str, Path] | None = None) -> dict:
    """Write ``library/<character>/<pose>.png``, ``library/backgrounds/<key>.png`` and ``library/manifest.json``; returns the manifest."""
    manifest: dict = {"version": 1, "characters": {}, "backgrounds": {}}
    for sheet, cells in SHEETS.items():
        source = raw / f"{sheet}.png"
        if not source.is_file():
            continue
        image = np.asarray(Image.open(source).convert("RGB"))
        for (character, pose, faces), cell in zip(cells, split_cells(key_sheet(image), len(cells))):
            file = Path(character) / f"{pose}.png"
            width, height = _save(cell, library / file)
            manifest["characters"].setdefault(character, {})[pose] = {"file": str(file), "size": [width, height], "faces": faces, "eyes": "closed" if pose == "lie" else "open"}
            if pose == "fly_mountain":
                free = strip_mountain(cell)
                file = Path(character) / "fly.png"
                width, height = _save(free, library / file)
                manifest["characters"][character]["fly"] = {"file": str(file), "size": [width, height], "faces": faces, "eyes": "open"}
    sheets = {name: raw / f"{name}.png" for name in BACKGROUNDS}
    sheets.update(extra_backgrounds or {})
    for name, keys in BACKGROUNDS.items():
        source = sheets.get(name)
        if source is None or not Path(source).is_file():
            continue
        picture = Image.open(source).convert("RGB")
        panel_width = picture.width / len(keys)
        for index, key in enumerate(keys):
            panel = picture.crop((round(index * panel_width) + 6, 4, round((index + 1) * panel_width) - 4, picture.height - 4))
            path = library / "backgrounds" / f"{key}.png"
            path.parent.mkdir(parents=True, exist_ok=True)
            panel.save(path)
            manifest["backgrounds"][key] = {"file": f"backgrounds/{key}.png", "size": list(panel.size)}
    library.mkdir(parents=True, exist_ok=True)
    (library / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
    return manifest
