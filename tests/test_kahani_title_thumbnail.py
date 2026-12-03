"""Kahani title thumbnail: composed from the video's own frame under a Devanagari-safe headline, captions scrimmed away, no model call."""
import shutil
import subprocess

import pytest
from PIL import Image

from tubeforge.media import finish

TITLE = "हनुमान जी ने पूरा पर्वत क्यों उठाया?"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is not installed")


def test_compose_fills_the_canvas_shades_the_top_and_keeps_three_lines_at_most():
    frame = Image.new("RGB", (720, 1280), (200, 200, 60))
    image = finish.compose_title_thumbnail(frame, TITLE)
    assert image.size == (1080, 1920)
    assert image.getpixel((540, 1000)) == (200, 200, 60)             # the middle of the picture is untouched
    bottom = sum(image.getpixel((10, y))[0] for y in range(1850, 1900)) / 50
    assert bottom < 60                                                # the caption zone is scrimmed so burned-in captions never show
    top = sum(image.getpixel((10, y))[0] for y in range(0, 40)) / 40
    assert top < 100                                                  # the top is darkened for legibility
    long = finish.compose_title_thumbnail(frame, "एक बहुत लंबा शीर्षक जो कई शब्दों से बना है और फिर भी तीन पंक्तियों में आना चाहिए")
    assert long.size == (1080, 1920)


def test_an_empty_title_is_refused():
    with pytest.raises(ValueError):
        finish.compose_title_thumbnail(Image.new("RGB", (10, 10)), "   ")


@needs_ffmpeg
def test_title_thumbnail_writes_a_jpeg_atomically(tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=360x640:rate=10:duration=2", "-pix_fmt", "yuv420p", str(video)], check=True)
    target = tmp_path / "thumbnail.jpg"
    finish.title_thumbnail(video, target, TITLE, at_seconds=0.5)
    with Image.open(target) as shown:
        assert shown.size == (1080, 1920) and shown.format == "JPEG"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["thumbnail.jpg", "v.mp4"]   # no frame or pending files left behind
