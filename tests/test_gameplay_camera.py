"""Webcam proposal logic on labelled controlled composites.

Every frame here is generated; the "face" is a magenta ellipse that a stub detector finds. This tests the decisions
(presence, stability, liveness, borders, plausibility, resolution independence). It is NOT creator evidence and says
nothing about YuNet on real faces; see the real-detector checks in docs/clip-gameplay-handoff.md.
"""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from tubeforge.clips.media.gameplay_camera import detect_camera, sample_times

N = 12


class BlobDetector:
    """Finds the magenta ellipse; the stand-in for a face detector."""
    def detect(self, frame):
        mask = cv2.inRange(frame, (200, 0, 200), (255, 90, 255))
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        out = []
        for i in range(1, count):
            x, y, w, h, area = stats[i]
            if area > 40:
                out.append((float(x), float(y), float(w), float(h), 0.95))
        return out


def game(width, height, t, rng):
    """A busy changing scene with static HUD bars (persistent edges that are not a camera)."""
    frame = np.full((height, width, 3), (40, 90, 40), np.uint8)
    for i in range(14):
        x, y = int((i * 97 + t * 131) % width), int((i * 61 + t * 73) % height)
        cv2.rectangle(frame, (x, y), (x + width // 9, y + height // 7), tuple(int(v) for v in rng.integers(30, 190, 3)), -1)
    cv2.rectangle(frame, (0, height - height // 14), (width, height), (20, 20, 20), -1)       # static bottom HUD bar
    cv2.line(frame, (width // 2, 0), (width // 2, height // 12), (230, 230, 230), 2)          # static HUD divider
    return frame


def face_ellipse(img, cx, cy, fw, fh, rng, still=False):
    cv2.ellipse(img, (int(cx), int(cy)), (int(fw / 2), int(fh / 2)), 0, 0, 360, (255, 20, 255), -1)
    if not still:  # a live person: lighting, noise and slight movement between samples
        cv2.circle(img, (int(cx + rng.integers(-4, 5)), int(cy + rng.integers(-4, 5))), max(2, int(fw / 9)), (255, 60, 255), -1)
    return img


def scene(width=960, height=540, kind="camera", cam=(0.74, 0.03, 0.24, 0.30), border=True, visible=lambda i: True, seed=1):
    rng = np.random.default_rng(seed)
    frames = []
    for i in range(N):
        frame = game(width, height, i, rng)
        cx0, cy0, cw, ch = int(cam[0] * width), int(cam[1] * height), int(cam[2] * width), int(cam[3] * height)
        if kind == "camera" and not border and visible(i):   # a chroma-keyed cut-out: just a live face over the game, no panel edge
            face_ellipse(frame, cx0 + cw / 2, cy0 + ch * 0.45, cw * 0.38, ch * 0.52, rng)
        elif kind == "camera" and visible(i):
            panel = np.full((ch, cw, 3), (120, 140, 160), np.uint8)
            panel += rng.integers(0, 12, panel.shape, dtype=np.uint8)
            face_ellipse(panel, cw / 2 + rng.integers(-2, 3), ch * 0.45, cw * 0.38, ch * 0.52, rng)
            frame[cy0:cy0 + ch, cx0:cx0 + cw] = panel
            if border:
                cv2.rectangle(frame, (cx0, cy0), (cx0 + cw - 1, cy0 + ch - 1), (255, 255, 255), 3)
        elif kind == "hud_portrait":
            cv2.rectangle(frame, (cx0, cy0), (cx0 + cw, cy0 + ch), (30, 30, 30), -1)            # scoreboard panel
            for row in range(5):
                cv2.putText(frame, f"PLAYER {row}  {row * 7}", (cx0 + 8, cy0 + 24 + row * 22), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
            face_ellipse(frame, cx0 + cw * 0.85, cy0 + ch * 0.2, cw * 0.18, ch * 0.2, rng, still=True)  # identical portrait icon
        elif kind == "scoreboard":
            cv2.rectangle(frame, (cx0, cy0), (cx0 + cw, cy0 + ch), (30, 30, 30), -1)
            for row in range(6):
                cv2.putText(frame, f"TEAM {row}  {row * 11}", (cx0 + 8, cy0 + 24 + row * 22), cv2.FONT_HERSHEY_SIMPLEX, .45, (255, 255, 255), 1)
        elif kind == "character":
            x = int(60 + (i * 83) % (width - 160))
            face_ellipse(frame, x, int(height * 0.55 + (i % 3) * 30), width * 0.07, height * 0.12, rng)
        frames.append(frame)
    return frames


def iou(a, b):
    ax1, ay1, bx1, by1 = a["x"] + a["w"], a["y"] + a["h"], b["x"] + b["w"], b["y"] + b["h"]
    inter = max(0, min(ax1, bx1) - max(a["x"], b["x"])) * max(0, min(ay1, by1) - max(a["y"], b["y"]))
    return inter / (a["w"] * a["h"] + b["w"] * b["h"] - inter)


TRUTH = {"x": 0.74, "y": 0.03, "w": 0.24, "h": 0.30}


def test_genuine_webcam_over_gameplay_is_proposed_confidently():
    result = detect_camera(scene(), BlobDetector())
    assert result["outcome"] == "camera" and result["confidence"] >= 0.7 and result["presence"] == 1.0
    assert iou(result["camera"], TRUTH) > 0.9, result


def test_resolution_does_not_change_the_normalized_rectangle():
    small = detect_camera(scene(640, 360), BlobDetector())
    large = detect_camera(scene(1280, 720), BlobDetector())
    assert small["outcome"] == large["outcome"] == "camera"
    assert all(abs(small["camera"][k] - large["camera"][k]) < 0.03 for k in "xywh")


def test_small_off_centre_camera_away_from_the_corner():
    truth = {"x": 0.04, "y": 0.50, "w": 0.18, "h": 0.26}
    result = detect_camera(scene(cam=(truth["x"], truth["y"], truth["w"], truth["h"])), BlobDetector())
    assert result["outcome"] in {"camera", "possible"} and iou(result["camera"], truth) > 0.75, result
    # Whatever it is called, it must contain the whole face (never cut the subject off).
    face = result["evidence"]["face"]
    assert result["camera"]["x"] <= face["x"] and result["camera"]["x"] + result["camera"]["w"] >= face["x"] + face["w"]


@pytest.mark.parametrize("kind", ["scoreboard", "hud_portrait", "character"])
def test_misleading_sources_get_no_camera(kind):
    result = detect_camera(scene(kind=kind), BlobDetector())
    assert result["outcome"] == "no_camera" and result["camera"] is None, result
    assert result["reasons"]


def test_gameplay_without_any_camera_or_face():
    result = detect_camera(scene(kind="none"), BlobDetector())
    assert result["outcome"] == "no_camera" and result["camera"] is None


def test_camera_that_disappears_is_not_confident():
    result = detect_camera(scene(visible=lambda i: i < 8), BlobDetector())   # present in 8 of 12 samples
    assert result["outcome"] == "possible" and result["confidence"] <= 0.6
    assert any("only" in reason for reason in result["reasons"])
    assert detect_camera(scene(visible=lambda i: i < 3), BlobDetector())["outcome"] == "no_camera"


def test_borderless_camera_is_only_a_possible_estimate_that_still_holds_the_face():
    result = detect_camera(scene(border=False, cam=(0.30, 0.30, 0.24, 0.30)), BlobDetector())
    assert result["outcome"] == "possible" and result["confidence"] <= 0.6
    face = result["evidence"]["face"]
    cam = result["camera"]
    assert cam["x"] <= face["x"] and cam["x"] + cam["w"] >= face["x"] + face["w"] and cam["y"] <= face["y"] and cam["y"] + cam["h"] >= face["y"] + face["h"]


def test_changing_frame_size_or_too_few_frames_gives_no_proposal():
    frames = scene()
    frames[3] = cv2.resize(frames[3], (640, 480))
    assert detect_camera(frames, BlobDetector())["camera"] is None
    assert detect_camera(scene()[:4], BlobDetector())["camera"] is None


def test_sample_times_cover_every_range_and_avoid_the_edges():
    times = sample_times([(10.0, 20.0), (50.0, 60.0)], 10)
    assert len(times) == 10 and all(10 < t < 20 or 50 < t < 60 for t in times)
    assert min(times) > 10.2 and max(times) < 59.8 and any(t < 20 for t in times) and any(t > 50 for t in times)
    assert sample_times([], 5) == []
