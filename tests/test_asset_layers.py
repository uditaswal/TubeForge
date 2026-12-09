import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tubeforge.assets import fonts, rights
from tubeforge.media import layers

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


def make(path, color, seconds=2.0, size="160x90", audio=False):
    cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s={size}:r=30:d={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=f=440:d={seconds}", "-shortest"]
    subprocess.run(cmd + ["-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def mean_luma(path, t):
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-vf", "scale=1:1,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return out[0]


def test_overlay_keeps_size_duration_and_audio_and_brightens_slightly(tmp_path):
    base = make(tmp_path / "base.mp4", "gray", audio=True)
    dust = make(tmp_path / "dust.mp4", "white", seconds=0.5)
    out = layers.apply_overlay(base, dust, tmp_path / "o.mp4", opacity=0.2, width=160, height=90)
    info = probe(out)
    assert {s["codec_type"] for s in info["streams"]} == {"video", "audio"} and abs(float(info["format"]["duration"]) - 2.0) < 0.2
    assert mean_luma(out, 1.0) > mean_luma(base, 1.0)


def test_overlay_opacity_is_limited_and_blocked_library_folders_refused(tmp_path):
    base, ov = make(tmp_path / "b.mp4", "gray"), make(tmp_path / "o.mp4", "white")
    with pytest.raises(layers.LayerError):
        layers.apply_overlay(base, ov, tmp_path / "x.mp4", opacity=0.9, width=160, height=90)
    lib = tmp_path / "lib"
    (lib / "new motin bg").mkdir(parents=True)
    bad = make(lib / "new motin bg" / "clip.mp4", "white")
    with pytest.raises(rights.RightsError):
        layers.apply_overlay(base, bad, tmp_path / "y.mp4", opacity=0.1, width=160, height=90, library_root=lib)


def test_paper_tear_reveals_b_where_matte_is_white(tmp_path):
    a, b = make(tmp_path / "a.mp4", "black"), make(tmp_path / "b.mp4", "white")
    matte = make(tmp_path / "m.mp4", "white")  # all white: B fully revealed
    out = layers.paper_tear(a, b, matte, tmp_path / "t.mp4", width=160, height=90, seconds=1.0)
    assert mean_luma(out, 0.5) > 200
    out2 = layers.paper_tear(a, b, matte, tmp_path / "t2.mp4", invert=True, width=160, height=90, seconds=1.0)
    assert mean_luma(out2, 0.5) < 50
    assert abs(float(probe(out)["format"]["duration"]) - 1.0) < 0.2


def test_font_registry_is_stable_rotating_and_gated(tmp_path):
    assert fonts.pick_family("arc-a") == fonts.pick_family("arc-a")
    assert len({fonts.pick_family(f"arc-{i}") for i in range(20)}) > 3
    assert fonts.pick_family("arc-a", exclude=(fonts.pick_family("arc-a"),)) != fonts.pick_family("arc-a")
    assert all(rights.verdict(rel) == "ok" for _, _, files in fonts.FAMILIES.values() for rel in files.values())
    assert "kruti" not in " ".join(f.lower() for f in fonts.FAMILIES)
    with pytest.raises(FileNotFoundError):
        fonts.font_file("Kadwa", "bold", tmp_path)
    lib = tmp_path / "lib"
    target = lib / fonts.FAMILIES["Kadwa"][2]["bold"]
    target.parent.mkdir(parents=True)
    target.write_bytes(b"x")
    assert fonts.font_file("Kadwa", "bold", lib) == target and "@font-face" in fonts.font_face_css("Kadwa", "bold", lib)
