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
    # Hanuman's second sheet: a native empty-handed flight, and the expressions the plan can ask for. "pose@expression" keys; calm is the default.
    "sheet-hanuman-extra": [("hanuman", "fly", "left"), ("hanuman", "stand@fierce", "front"), ("hanuman", "stand@grief", "front"),
                            ("hanuman", "raise_sword", "front"), ("hanuman", "point@fierce", "left"), ("hanuman", "kneel@grief", "left")],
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
HOLDS_MOUNTAIN = {"crouch_lift", "raise_mountain", "fly_mountain"}   # poses whose picture includes the mountain it carries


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


def despill_halo(rgba: np.ndarray) -> np.ndarray:
    """Clear the green key fringe that survives inside a glowing halo: pixels clearly greener than red and blue go transparent, edge pixels are despilled."""
    data = rgba.astype(np.int32)
    greenish = data[..., 1] - np.maximum(data[..., 0], data[..., 2])
    data[..., 3] = np.where(greenish > 28, 0, data[..., 3])
    data[..., 1] = np.where(greenish > 0, np.minimum(data[..., 1], np.maximum(data[..., 0], data[..., 2]) + 6), data[..., 1])
    return data.clip(0, 255).astype(np.uint8)


def _save(rgba: np.ndarray, path: Path) -> tuple[int, int]:
    big = cv2.resize(rgba, (rgba.shape[1] * UPSCALE, rgba.shape[0] * UPSCALE), interpolation=cv2.INTER_LANCZOS4)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(big, "RGBA").save(path)
    return big.shape[1], big.shape[0]


def build(raw: Path, library: Path, extra_backgrounds: dict[str, Path] | None = None, *, sheets: dict | None = None, backgrounds: dict | None = None,
          names: dict | None = None, roles: dict | None = None, same_as: dict | None = None, halo: list | None = None, meta: dict | None = None) -> dict:
    """Write ``library/<character>/<pose>.png``, ``library/backgrounds/<key>.png`` and ``library/manifest.json``; returns the manifest.
    ``sheets`` and ``backgrounds`` replace the built-in Ramayana layout (see ``scripts/build_cast_library.py --spec``): sheet name -> cells of (character, pose, faces), background sheet name -> keys.
    ``names`` (character -> the Hindi words that name them), ``roles`` (character -> "child" for art that shows a baby) and ``same_as`` (character -> the character it
    is a variant of, e.g. a mother holding her baby) feed the picture checks in ``qa.py``. ``meta`` is ``{"story": ..., "characters": {id: {"tags": [...]}}}`` for the art catalogue. ``halo`` lists characters drawn with a glow whose green key fringe is cleared."""
    sheet_layout = {name: [tuple(cell) for cell in cells] for name, cells in (sheets if sheets is not None else SHEETS).items()}
    background_layout = backgrounds if backgrounds is not None else BACKGROUNDS
    manifest: dict = {"version": 1, "characters": {}, "backgrounds": {}, "names": names or {}, "roles": roles or {}, "same_as": same_as or {}, "meta": meta or {}}
    carriers: dict[str, tuple[np.ndarray, str]] = {}   # character -> (original-size cut of fly_mountain, faces), for a flagged fallback flight
    for sheet, cells in sheet_layout.items():
        source = raw / f"{sheet}.png"
        if not source.is_file():
            continue
        image = np.asarray(Image.open(source).convert("RGB"))
        for (character, pose, faces), cell in zip(cells, split_cells(key_sheet(image), len(cells))):
            base, _, expression = pose.partition("@")
            file = Path(character) / f"{pose.replace('@', '-')}.png"
            width, height = _save(despill_halo(cell) if character in (halo or ()) else cell, library / file)
            if pose == "fly_mountain":
                carriers[character] = (cell, faces)
            manifest["characters"].setdefault(character, {})[pose] = {
                "file": str(file), "size": [width, height], "faces": faces, "eyes": "closed" if base == "lie" else "open",
                "expression": expression or "calm", "holds": "mountain" if base in HOLDS_MOUNTAIN else None, "needs_native": False}
    # a flight with empty hands is only ever drawn natively; when the sheets lack one, derive it and FLAG it (the hand is still posed to carry)
    for character, (cell, faces) in carriers.items():
        poses = manifest["characters"][character]
        if "fly" not in poses:
            width, height = _save(strip_mountain(cell), library / character / "fly.png")
            poses["fly"] = {"file": str(Path(character) / "fly.png"), "size": [width, height], "faces": faces, "eyes": "open",
                            "expression": "calm", "holds": None, "needs_native": True}
    background_sheets = {name: raw / f"{name}.png" for name in background_layout}
    background_sheets.update(extra_backgrounds or {})
    for name, keys in background_layout.items():
        source = background_sheets.get(name)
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
