import numpy as np
import pytest

from scripts.series import parallax
from scripts.series import make_ambient_preview as preview


@pytest.fixture
def scene(monkeypatch):
    monkeypatch.setattr(parallax, 'OUT_W', 72)
    monkeypatch.setattr(parallax, 'OUT_H', 128)
    monkeypatch.setattr(parallax, 'BIG_W', 80)
    monkeypatch.setattr(parallax, 'BIG_H', 142)
    y, x = np.mgrid[:128, :72]
    image = np.stack((80 + x, 90 + y // 3, 110 + x // 2), axis=-1).astype(np.uint8)
    image[75:] = (35, 115, 180)
    depth = (x / 72).astype(np.float32)
    return image, depth


def legacy(image, depth, crop, count):
    import cv2
    big, dep = parallax._prepare(image, depth, crop)
    u, v = np.meshgrid(np.arange(parallax.OUT_W, dtype=np.float32), np.arange(parallax.OUT_H, dtype=np.float32))
    k = parallax.BIG_W / parallax.OUT_W
    result = []
    for i in range(count):
        t = i / max(1, count - 1)
        e = t * t * (3 - 2 * t)
        z = 1.0 + 0.07 * e
        sx = parallax.BIG_W / 2 + (u - parallax.OUT_W / 2) * k / z
        sy = parallax.BIG_H / 2 + (v - parallax.OUT_H / 2) * k / z
        d = cv2.remap(dep, sx, sy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        shift = 34.0 * (e - .5) * 2 * (d - .45)
        result.append(cv2.remap(big, sx + shift, sy + .25 * shift, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT))
    return result


def test_default_matches_legacy(scene):
    image, depth = scene
    actual = list(parallax.frames(image, depth, (0, 0, 1), 4))
    assert all(np.array_equal(a, b) for a, b in zip(actual, legacy(image, depth, (0, 0, 1), 4)))


def test_ambient_bounded_deterministic_and_shape(scene):
    image, depth = scene
    plain = list(parallax.frames(image, depth, (0, 0, 1), 12, fps=4))
    def render():
        return list(parallax.frames(image, depth, (0, 0, 1), 12, fps=4, ambient=True, shot_index=2))
    first, second = render(), render()
    assert all(np.array_equal(a, b) for a, b in zip(first, second))
    assert all(a.shape == (128, 72, 3) and a.dtype == np.uint8 for a in first)
    diff = np.mean(np.abs(np.asarray(first, dtype=np.float32) - np.asarray(plain, dtype=np.float32)))
    assert .2 < diff < 6


def test_water_colour_and_position():
    red = np.full((100, 100, 3), (200, 20, 20), np.uint8)
    depth = np.ones((100, 100), np.float32)
    assert not parallax.water_mask(red, depth).any()
    red[70:] = (30, 120, 180)
    assert parallax.water_mask(red, depth)[80:].mean() > .5


def test_preview_protects_episode_and_existing_outputs(tmp_path, monkeypatch):
    monkeypatch.setattr(preview, 'ROOT', tmp_path)
    episode = tmp_path / 'data' / 'series' / 'example' / 'ep01'
    episode.mkdir(parents=True)
    with pytest.raises(ValueError):
        preview.preview_paths(episode, episode / 'work' / 'video')
    good = episode / 'work' / 'experimental' / 'compare'
    plain, _ = preview.preview_paths(episode, good)
    plain.parent.mkdir(parents=True)
    plain.touch()
    with pytest.raises(FileExistsError):
        preview.preview_paths(episode, good)
    with pytest.raises(ValueError):
        preview.preview_paths(episode, episode.parent / 'ep02' / 'work' / 'video')
