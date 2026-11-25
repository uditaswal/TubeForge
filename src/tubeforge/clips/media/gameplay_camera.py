"""Conservative local webcam detection for gameplay sources.

Purpose: *propose* a camera rectangle for the creator to accept. A wrong confident crop is worse than none, so
every claim needs several independent pieces of evidence and anything weaker is reported as ``possible`` (never
applied automatically) or ``no_camera``.

Evidence required for ``camera`` (confident):
* a face found by the bundled YuNet model in most samples spread over the clip (presence),
* the same position and size in every sample (a moving game character is not a webcam),
* real pixel change inside the face between samples (a static HUD portrait or avatar icon does not breathe),
* a persistent straight border on every side that is not the frame edge (a scoreboard has no face; a face-less
  panel is never proposed),
* a plausible camera rectangle (size, aspect, face share).
Missing only the border evidence gives ``possible`` with a padded estimate. Everything is measured in normalized
source coordinates so a different resolution gives the same rectangle. No model call, no network, no weights are
downloaded; if the bundled model cannot load the outcome is ``unavailable`` (Haar is deliberately not used here).

Known limits: face-less cameras (empty chair, mask/avatar), cameras without any border contrast (reported as
``possible``), several stable faces (ambiguous, ``possible``), and a camera present in only part of the clip.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

ANALYSIS_WIDTH = 960
SAMPLE_COUNT = 12
FACE_SCORE = 0.75
FACE_AREA = (0.0008, 0.09)          # fraction of the frame; a camera face is small, a close-up is not a webcam
STABLE_CENTER = 0.25                # centre std as a fraction of face width
STABLE_SIZE = 0.20                  # width std as a fraction of median width
LIVE_MIN = 1.5                      # mean abs grey change inside the face between samples
PRESENT_CONFIDENT = 0.8
PRESENT_POSSIBLE = 0.4
FACE_SHARE = (0.10, 0.65)           # face width / camera width (a wide shot of a distant person is ~10%)
BORDER_COVERAGE = 0.8
BORDER_SNAP = 0.03                  # an edge this close to the frame border is the border

Face = Tuple[float, float, float, float, float]


def sample_times(ranges: Sequence[Tuple[float, float]], count: int = SAMPLE_COUNT) -> List[float]:
    """Times spread over the kept ranges (by duration), staying clear of the first and last 3%."""
    spans = [(a, b) for a, b in ranges if b > a]
    total = sum(b - a for a, b in spans)
    if total <= 0:
        return []
    times = []
    for i in range(count):
        offset = total * (0.03 + 0.94 * (i + 0.5) / count)
        for a, b in spans:
            if offset <= b - a or (a, b) == spans[-1]:
                times.append(min(b - 1e-3, a + min(offset, b - a)))
                break
            offset -= b - a
    return times


def read_frames(path: Path, times: Sequence[float]) -> List[np.ndarray]:
    """Decoded frames scaled to the analysis width. Frames that cannot be read are skipped."""
    capture = cv2.VideoCapture(str(path))
    frames: List[np.ndarray] = []
    try:
        for t in times:
            capture.set(cv2.CAP_PROP_POS_MSEC, float(t) * 1000)
            ok, frame = capture.read()
            if not ok or frame is None or frame.size == 0:
                continue
            h, w = frame.shape[:2]
            scale = ANALYSIS_WIDTH / float(w)
            frames.append(cv2.resize(frame, (ANALYSIS_WIDTH, max(2, int(round(h * scale)))), interpolation=cv2.INTER_AREA))
    finally:
        capture.release()
    return frames


def _cluster(per_frame: List[List[Face]]) -> List[List[Tuple[int, Face]]]:
    clusters: List[List[Tuple[int, Face]]] = []
    for index, faces in enumerate(per_frame):
        for face in faces:
            cx, cy = face[0] + face[2] / 2, face[1] + face[3] / 2
            for cluster in clusters:
                ref = np.median(np.asarray([f for _, f in cluster]), axis=0)
                rx, ry = ref[0] + ref[2] / 2, ref[1] + ref[3] / 2
                if abs(cx - rx) <= ref[2] * 0.6 and abs(cy - ry) <= ref[3] * 0.6 and 0.7 <= face[2] / ref[2] <= 1.4 and all(i != index for i, _ in cluster):
                    cluster.append((index, face))
                    break
            else:
                clusters.append([(index, face)])
    return clusters


def _grey(frame: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)


def _motion(greys: List[np.ndarray], members: List[Tuple[int, Face]], box: Tuple[int, int, int, int]) -> float:
    x0, y0, x1, y1 = box
    ordered = sorted(i for i, _ in members)
    diffs = [float(np.abs(greys[b][y0:y1, x0:x1] - greys[a][y0:y1, x0:x1]).mean()) for a, b in zip(ordered, ordered[1:])]
    return float(np.median(diffs)) if diffs else 0.0


def _border(greys: List[np.ndarray], face: Tuple[float, float, float, float], axis: str, direction: int, frame_size: Tuple[int, int]) -> Optional[Tuple[float, float]]:
    """Nearest persistent straight border on one side of the face, as (position_px, coverage). None if absent."""
    height, width = frame_size
    fx, fy, fw, fh = face
    # Edge strength that survives in most samples: low percentile over time of the absolute gradient.
    if axis == "x":
        r0, r1 = int(max(0, fy + fh * 0.1)), int(min(height, fy + fh * 0.9))
        if r1 - r0 < 4:
            return None
        grads = np.stack([np.abs(np.diff(g[r0:r1], axis=1)) for g in greys])
        persistent = np.percentile(grads, 30, axis=0)
        strong = persistent > max(8.0, float(np.median(persistent)) * 3.0)
        coverage = strong.mean(axis=0)          # per column: share of face rows with a persistent edge
        near, far = (fw / FACE_SHARE[1] - fw) / 2, fw / FACE_SHARE[0] * 0.65
        start = fx - far if direction < 0 else fx + fw + near
        end = fx - near if direction < 0 else fx + fw + far
        edge_limit = width
    else:
        c0, c1 = int(max(0, fx + fw * 0.1)), int(min(width, fx + fw * 0.9))
        if c1 - c0 < 4:
            return None
        grads = np.stack([np.abs(np.diff(g[:, c0:c1], axis=0)) for g in greys])
        persistent = np.percentile(grads, 30, axis=0)
        strong = persistent > max(8.0, float(np.median(persistent)) * 3.0)
        coverage = strong.mean(axis=1)
        near, far = fh * 0.25, fh * 3.6
        start = fy - far if direction < 0 else fy + fh + near
        end = fy - near if direction < 0 else fy + fh + far
        edge_limit = height
    lo, hi = int(max(0, start)), int(min(edge_limit - 1, end))
    if hi - lo < 2:
        return None
    window = coverage[lo:hi]
    candidates = np.where(window >= BORDER_COVERAGE)[0]
    if candidates.size == 0:
        return None
    pick = candidates[-1] if direction < 0 else candidates[0]  # the one closest to the face
    return float(lo + pick + 1), float(window[pick])


def detect_camera(frames: List[np.ndarray], detector: Any, *, source_size: Optional[Tuple[int, int]] = None) -> Dict[str, Any]:
    """Analyse already-decoded frames. ``detector.detect(frame_bgr)`` returns (x, y, w, h, score) boxes."""
    result: Dict[str, Any] = {"outcome": "no_camera", "confidence": 0.0, "camera": None, "reasons": [], "samples": len(frames),
                              "presence": 0.0, "evidence": {}}
    reasons: List[str] = result["reasons"]
    if len(frames) < 6:
        reasons.append("fewer than six frames could be read, so there is not enough evidence")
        return result
    sizes = {(f.shape[0], f.shape[1]) for f in frames}
    if len(sizes) != 1:
        reasons.append("the frame size or aspect changes across the clip; no camera is proposed")
        return result
    height, width = frames[0].shape[:2]
    per_frame: List[List[Face]] = []
    for frame in frames:
        faces = [f for f in detector.detect(frame) if f[4] >= FACE_SCORE and FACE_AREA[0] <= f[2] * f[3] / (width * height) <= FACE_AREA[1]]
        per_frame.append(faces)
    clusters = sorted(_cluster(per_frame), key=lambda c: len(c), reverse=True)
    result["evidence"]["faces_per_sample"] = [len(f) for f in per_frame]
    if not clusters or len(clusters[0]) < len(frames) * PRESENT_POSSIBLE:
        reasons.append("no face is visible in enough of the clip; nothing looks like a webcam")
        return result
    best = clusters[0]
    boxes = np.asarray([f for _, f in best])
    presence = len(best) / len(frames)
    result["presence"] = round(presence, 3)
    centres = boxes[:, :2] + boxes[:, 2:4] / 2
    face_w, face_h = float(np.median(boxes[:, 2])), float(np.median(boxes[:, 3]))
    drift = (float(np.std(centres[:, 0])) / face_w, float(np.std(centres[:, 1])) / face_w, float(np.std(boxes[:, 2])) / face_w)
    result["evidence"]["drift"] = [round(v, 3) for v in drift]
    if max(drift[0], drift[1]) > STABLE_CENTER or drift[2] / 1.0 > STABLE_SIZE:
        reasons.append("the face moves around the frame like a game character, not a fixed camera")
        return result
    median = np.median(boxes, axis=0)
    face = (float(median[0]), float(median[1]), float(median[2]), float(median[3]))
    greys = [_grey(f) for f in frames]
    box = (int(face[0]), int(face[1]), int(face[0] + face[2]), int(face[1] + face[3]))
    motion = _motion(greys, best, box)
    result["evidence"]["face_motion"] = round(motion, 2)
    if motion < LIVE_MIN:
        reasons.append("the face never changes between samples, so it looks like a HUD portrait or icon, not a live camera")
        return result
    others = [c for c in clusters[1:] if len(c) >= len(frames) * PRESENT_CONFIDENT]
    ambiguous = bool(others)
    if ambiguous:
        reasons.append("more than one face stays in place; the proposal may be the wrong one")

    sides = {"left": _border(greys, face, "x", -1, (height, width)), "right": _border(greys, face, "x", 1, (height, width)),
             "top": _border(greys, face, "y", -1, (height, width)), "bottom": _border(greys, face, "y", 1, (height, width))}
    snap = {"left": face[0] < width * 0.12, "right": face[0] + face[2] > width * 0.88, "top": face[1] < height * 0.12, "bottom": face[1] + face[3] > height * 0.88}
    found = {k: v for k, v in sides.items() if v is not None}
    result["evidence"]["borders"] = {k: (None if v is None else {"px": round(v[0], 1), "coverage": round(v[1], 2)}) for k, v in sides.items()}
    def assemble(found):
        """The rectangle implied by the borders found (the rest estimated around the face), or None if implausible."""
        known = {k: (k in found) or snap[k] for k in sides}
        x0 = 0.0 if (snap["left"] and "left" not in found) else (found["left"][0] if "left" in found else None)
        x1 = float(width) if (snap["right"] and "right" not in found) else (found["right"][0] if "right" in found else None)
        y0 = 0.0 if (snap["top"] and "top" not in found) else (found["top"][0] if "top" in found else None)
        y1 = float(height) if (snap["bottom"] and "bottom" not in found) else (found["bottom"][0] if "bottom" in found else None)
        cam_w = (face[2] / 0.40)
        if x0 is None and x1 is None:
            x0 = face[0] + face[2] / 2 - cam_w / 2
            x1 = x0 + cam_w
        elif x0 is None:
            x0 = x1 - cam_w
        elif x1 is None:
            x1 = x0 + cam_w
        cam_h_default = (x1 - x0) * 9 / 16
        if y0 is None and y1 is None:
            y0 = face[1] + face[3] / 2 - cam_h_default * 0.46
            y1 = y0 + cam_h_default
        elif y0 is None:
            y0 = y1 - cam_h_default
        elif y1 is None:
            y1 = y0 + cam_h_default
        x0, y0, x1, y1 = max(0.0, x0), max(0.0, y0), min(float(width), x1), min(float(height), y1)
        # (only sides whose border was NOT measured snap onto a nearby frame edge; a measured border stays where it is)
        if "left" not in found and x0 < width * BORDER_SNAP: x0 = 0.0
        if "top" not in found and y0 < height * BORDER_SNAP: y0 = 0.0
        if "right" not in found and x1 > width * (1 - BORDER_SNAP): x1 = float(width)
        if "bottom" not in found and y1 > height * (1 - BORDER_SNAP): y1 = float(height)
        cw, ch = x1 - x0, y1 - y0
        plausible = (0.10 * width <= cw <= 0.55 * width and 0.10 * height <= ch <= 0.65 * height and 0.6 <= cw / ch <= 2.4
                     and FACE_SHARE[0] <= face[2] / cw <= FACE_SHARE[1]
                     and x0 <= face[0] and y0 <= face[1] and face[0] + face[2] <= x1 and face[1] + face[3] <= y1)
        return (x0, y0, cw, ch, not all(known.values())) if plausible else None

    assembled = assemble(found)
    if assembled is None and found:  # a static HUD edge near the face can masquerade as a border: fall back to a pure estimate
        reasons.append("a straight edge near the face gave an implausible rectangle (likely a HUD element), so the borders were ignored")
        found = {}
        assembled = assemble(found)
    if assembled is None:
        reasons.append("the face is stable and live, but no plausible camera rectangle fits around it")
        result["outcome"], result["confidence"] = "no_camera", 0.0
        return result
    x0, y0, cw, ch, estimated = assembled
    rect = {"x": round(x0 / width, 4), "y": round(y0 / height, 4), "w": round(cw / width, 4), "h": round(ch / height, 4)}
    border_strength = float(np.mean([v[1] for v in found.values()])) if found else 0.0
    confidence = 0.35 + 0.35 * (1 if not estimated else 0) + 0.15 * border_strength + 0.15 * min(1.0, (presence - 0.4) / 0.6)
    if estimated:
        reasons.append("no persistent border was found on every side, so the rectangle is an estimate around the face; check it before using it")
    if presence < PRESENT_CONFIDENT:
        reasons.append(f"the camera is visible in only {round(presence * 100)}% of the samples; it may disappear during the clip")
    confident = (not estimated) and presence >= PRESENT_CONFIDENT and not ambiguous
    result.update(outcome="camera" if confident else "possible", camera=rect, confidence=round(min(confidence, 0.95) if confident else min(confidence, 0.6), 2))
    result["evidence"]["face"] = {"x": round(face[0] / width, 4), "y": round(face[1] / height, 4), "w": round(face[2] / width, 4), "h": round(face[3] / height, 4)}
    return result


def detect_camera_in_file(path: Path, ranges: Sequence[Tuple[float, float]], detector: Any = None, *, count: int = SAMPLE_COUNT) -> Dict[str, Any]:
    """Decode samples across ``ranges`` of a source file and run the detector. ``unavailable`` when the model is missing."""
    if detector is None:
        from .face_detection import open_yunet_detector
        detector = open_yunet_detector(score_threshold=FACE_SCORE)
        if detector is None:
            return {"outcome": "unavailable", "confidence": 0.0, "camera": None, "reasons": ["the bundled face model could not be loaded on this machine"], "samples": 0, "presence": 0.0, "evidence": {}}
    frames = read_frames(Path(path), sample_times(ranges, count))
    return detect_camera(frames, detector)
