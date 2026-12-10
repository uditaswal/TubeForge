import copy
import json
from pathlib import Path
from zipfile import ZipFile

import pytest

from tubeforge.carousel import build, captions, load_spec, render_html, validate_spec
from tubeforge.carousel.export import CAPTION_LIMITS, _x_length

FIXTURES = Path(__file__).resolve().parents[1] / "config" / "carousels"
SLUGS = ("laravel-go-rust", "observability-payment", "system-design")


@pytest.fixture
def spec():
    return load_spec(FIXTURES / SLUGS[0] / "spec.json")


@pytest.mark.parametrize("slug", SLUGS)
def test_fixture_and_caption_limits(slug):
    spec = load_spec(FIXTURES / slug / "spec.json")
    assert spec["slides"][-1]["kind"] == "cta"
    copy = captions(spec)
    assert copy.keys() == CAPTION_LIMITS.keys()
    for platform, value in copy.items():
        count = _x_length(value, ()) if platform == "x" else len(value)
        assert count <= CAPTION_LIMITS[platform]
        assert "Check the link in the description for the full video." in value


def test_validation_errors(spec):
    short = copy.deepcopy(spec)
    short["slides"] = short["slides"][:4]
    with pytest.raises(ValueError, match="5 to 10"):
        validate_spec(short)

    bad_cta = copy.deepcopy(spec)
    bad_cta["slides"].insert(-2, bad_cta["slides"].pop())
    with pytest.raises(ValueError, match="last slide"):
        validate_spec(bad_cta)

    bad_url = copy.deepcopy(spec)
    bad_url["short_video"]["url"] = "javascript:alert(1)"
    with pytest.raises(ValueError, match="short_video.url"):
        validate_spec(bad_url)

    spec["slides"][0]["body"] = "a" * 161
    with pytest.raises(ValueError, match=r"slide 1.body exceeds 160"):
        validate_spec(spec)


def test_caption_link_placement_and_x_weight(spec):
    long = "https://example.com/watch/" + "a" * 190
    short = "https://example.com/shorts/" + "z" * 30
    spec["long_video"]["url"] = long
    spec["short_video"]["url"] = short
    copy = captions(spec)
    assert long in copy["x"] and short in copy["x"]
    assert len(copy["x"]) > 280
    assert _x_length(copy["x"], (long, short)) <= 280
    assert long in copy["threads"] and short not in copy["threads"]
    assert long in copy["facebook"] and short in copy["facebook"]
    for platform in ("youtube_post", "instagram"):
        assert long not in copy[platform] and short not in copy[platform]
        assert spec["long_video"]["title"] in copy[platform]
    assert _x_length("é e\u0301 漢字", ()) == 8
    spec["slides"][0]["body"] = "漢" * 160
    with pytest.raises(ValueError, match="x caption exceeds 280"):
        captions(spec)


def test_caption_overflow_in_threads(spec):
    spec["long_video"]["note"] = "a" * 501
    with pytest.raises(ValueError, match="threads caption exceeds 500"):
        captions(spec)


def test_html_escapes_spec_and_has_both_ctas(spec):
    spec["slides"][0]["headline"] = "<script>alert(1)</script>"
    spec["long_video"]["url"] = "https://example.com/watch?v=one&when=now"
    spec["short_video"]["url"] = "https://example.com/shorts/two"
    page = render_html(spec, "1:1")
    assert 'data-ratio="1:1"' in page
    assert 'id="x-legacy-4"' in page
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;" in page
    assert 'href="https://example.com/watch?v=one&amp;when=now"' in page
    assert 'href="https://example.com/shorts/two"' in page
    with pytest.raises(ValueError, match="ratio"):
        render_html(spec, "16:9")


def test_build(tmp_path, spec):
    out = tmp_path / "out"
    out.mkdir()

    def fake_renderer(html, captures):
        assert 'id="full-1"' in html
        assert len(captures) == 2 * len(spec["slides"]) + 4
        for capture in captures:
            capture.path.write_bytes(f"{capture.ratio}, {capture.edit}, {capture.position}".encode())

    archive = build(FIXTURES / SLUGS[0] / "spec.json", out, render=fake_renderer)
    images = {
        f"{ratio}/{i:02}.png"
        for ratio, count in (("4x5", 6), ("1x1", 6), ("x-legacy", 4))
        for i in range(1, count + 1)
    }
    assert archive == out / "laravel-go-rust.zip"
    with ZipFile(archive) as bundle:
        assert set(bundle.namelist()) == images | {"captions.json", "README.txt", "alt.txt"}
        for name in bundle.namelist():
            assert bundle.read(name) == (out / name).read_bytes()
    assert json.loads((out / "captions.json").read_text()) == captions(spec)
    assert "full deck slides 1, 2, 3 and 6" in (out / "README.txt").read_text()


def test_incomplete_render_never_promotes(tmp_path):
    out = tmp_path / "out"
    with pytest.raises(RuntimeError, match="did not produce"):
        build(FIXTURES / SLUGS[0] / "spec.json", out, render=lambda *_: None)
    assert list(tmp_path.iterdir()) == []
