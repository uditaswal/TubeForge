import json
import shutil
import subprocess
from pathlib import Path

import pytest
from pydantic import ValidationError

from tubeforge.docu.images import FolderProvider, ImageError, PlaceholderProvider
from tubeforge.rendering.illustrated import (FRAMINGS, IllustratedPlan, IllustratedScene, build_filter_script,
                                             collect_stills, render_silent, shot_plan)
from tubeforge.rendering.illustrated.shots import CROPS
from tubeforge.rendering.shorts.encode import RenderCancelled


def scene(**over):
    base = dict(narration="एक राजा ने सात बच्चे देखे", caption_lines=["Ek raja ne saat|bache dekhe"], image_prompt="a river at dawn")
    base.update(over)
    return IllustratedScene(**base)


def plan(n=4, **over):
    return IllustratedPlan(title="t", voice="hf_alpha", scenes=[scene() for _ in range(n)], **over)


def test_schema_accepts_valid_and_enforces_scene_count():
    assert len(plan(4).scenes) == 4 and len(plan(12).scenes) == 12
    with pytest.raises(ValidationError):
        plan(3)
    with pytest.raises(ValidationError):
        plan(13)


@pytest.mark.parametrize("over", [
    dict(narration="Ek raja"), dict(narration="राजा king queen prince"), dict(caption_lines=["a very long caption line over limit|ok"]),
    dict(caption_lines=["a|b|c"]), dict(caption_lines=[]), dict(image_prompt="  "), dict(caption_lines=["राजा|नदी"]),
    dict(extra_field=1)])
def test_schema_rejects(over):
    with pytest.raises(ValidationError):
        scene(**over)


def test_narration_allows_up_to_two_latin_words():
    assert scene(narration="राजा king").narration == "राजा king"
    assert scene(narration="राजा 7 नदी, king queen").narration


def test_caption_sanitising_removes_drawtext_hazards():
    s = scene(caption_lines=["Raja's son: wow|100% \"sure\""])
    assert s.caption_lines == ["Rajas son wow|100 sure"]


def test_unknown_source_rejected():
    from tubeforge.rendering.illustrated import IllustratedSource
    with pytest.raises(ValidationError):
        IllustratedPlan(title="t", voice="v", scenes=[scene(source_ids=["x"]) for _ in range(4)], sources=[IllustratedSource(id="a")])


TIMES = [(0.0, 5.0), (5.0, 9.6), (9.6, 12.0), (12.0, 20.5), (20.5, 23.0)]


def test_shot_plan_deterministic_and_tiles_exactly():
    shots = shot_plan(TIMES)
    assert shots == shot_plan(TIMES)
    for i, (a, b) in enumerate(TIMES):
        mine = [s for s in shots if s.scene_index == i]
        assert mine[0].scene_start and not any(s.scene_start for s in mine[1:])
        assert mine[0].start == pytest.approx(a) and mine[0].framing == "wide"
        assert sum(s.dur for s in mine) == pytest.approx(b - a, abs=1e-9)
        for x, y in zip(mine, mine[1:]):
            assert x.start + x.dur == pytest.approx(y.start)
    assert all(1.2 <= s.dur <= 4.0 for s in shots)
    assert {s.framing for s in shots} <= set(FRAMINGS)


def test_crop_table_never_over_upscales_and_stays_in_frame():
    for x, y, s in CROPS.values():
        assert s >= 0.6 and x + s <= 1.0 + 1e-9 and y + s <= 1.0 + 1e-9


def test_filter_script_text_escapes_and_bounds():
    p = plan(4)
    times = [(0.0, 3.0), (3.0, 6.0), (6.0, 9.0), (9.0, 12.0)]
    shots = shot_plan(times)
    text = build_filter_script(p, shots, times, width=1080, height=1920, fps=24)
    assert text.count("zoompan") == len(shots) and f"concat=n={len(shots)}" in text
    assert "'" not in text.split("text='")[1].split("':fontcolor")[0]
    import re
    for t0, t1 in re.findall(r"between\(t,([\d.]+),([\d.]+)\)", text):
        assert 0 <= float(t0) < float(t1) <= 12.0
    from tubeforge.rendering.illustrated.renderer import escape_drawtext
    assert escape_drawtext("a:b%c'd") == "a\\:b\\%cd"


def test_stills_folder_budget_and_placeholder(tmp_path):
    p = plan(4)
    with pytest.raises(ImageError):
        collect_stills(p, tmp_path / "empty", FolderProvider())
    paths = collect_stills(p, tmp_path / "ph", PlaceholderProvider())
    assert len(paths) == 4 and all(x.is_file() for x in paths)
    with pytest.raises(ImageError):
        collect_stills(p, tmp_path / "ph2", PlaceholderProvider(), max_images=2)


def test_cancel_before_start(tmp_path):
    p = plan(4)
    times = [(0.0, 3.0), (3.0, 6.0), (6.0, 9.0), (9.0, 12.0)]
    with pytest.raises(RenderCancelled):
        render_silent(p, shot_plan(times), times, [tmp_path / "x.png"] * 4, tmp_path / "o.mp4", cancelled=lambda: True)
    assert not (tmp_path / "o.mp4").exists()


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("nice"), reason="ffmpeg needed")
def test_tiny_real_render(tmp_path):
    from PIL import Image
    p = IllustratedPlan(title="t", voice="v", scenes=[scene() for _ in range(4)])
    imgs = []
    for i, colour in enumerate([(200, 60, 60), (60, 200, 60), (60, 60, 200), (200, 200, 60)]):
        path = tmp_path / f"s{i}.png"
        Image.new("RGB", (640, 360), colour).save(path)
        imgs.append(path)
    times = [(0.0, 0.75), (0.75, 1.5), (1.5, 2.25), (2.25, 3.0)]
    shots = shot_plan(times)
    out = render_silent(p, shots, times, imgs, tmp_path / "out.mp4", width=160, height=284, fps=8)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
                               capture_output=True, text=True, check=True).stdout)
    assert abs(dur - 3.0) <= 0.2
    assert out.stat().st_size < 300_000
    assert not list(tmp_path.glob("*.part*"))
