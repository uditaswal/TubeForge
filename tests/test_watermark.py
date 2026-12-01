"""The watermark (docs/watermark.md): chosen per video in Studio, off by default, channel name as the default text, safe-zone placement."""
import io
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image
from pydantic import ValidationError

from tubeforge.domain import watermark_choices as choices
from tubeforge.media import watermark as wm

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")
ROOT = Path(__file__).resolve().parents[1]


def request(**extra):
    from tubeforge.domain.contracts import ContentRequest
    base = dict(topic="t", angle="a", target_duration_seconds=36, language="en", audience="g", prompt_version="m6-content-v8", aspect_ratio="9:16",
                sources=[{"source_id": "s", "url": "https://example.com/", "title": "T", "excerpt": "x"}])
    return ContentRequest(**base, **extra)


def ink(picture: Image.Image) -> float:
    return float(np.asarray(picture.getchannel("A")).astype(float).sum())


# --- the request contract: off by default, exact, never part of the script ---------------------------------------------

def test_a_request_without_a_watermark_is_unchanged_and_a_style_never_changes_the_script_identity():
    from tubeforge.domain.contracts import generation_request_content, generation_request_key_payload
    plain, styled = request(), request(channel_watermark="Kahani Katha", watermark_style={"font": "montserrat", "color": "gold", "italic": True})
    assert "watermark_style" not in json.loads(plain.model_dump_json()) and "channel_watermark" not in plain.model_dump()
    assert json.loads(styled.model_dump_json())["watermark_style"]["font"] == "montserrat"
    assert generation_request_key_payload(styled) == generation_request_key_payload(plain)
    assert generation_request_content(styled).watermark_style is None and generation_request_content(styled).channel_watermark is None
    assert styled.watermark_style == choices.WatermarkStyle(font="montserrat", color="gold", italic=True)       # the job keeps its own choice


@pytest.mark.parametrize("style,message", [
    ({"font": "comic-sans"}, "font must be one of"), ({"color": "pink"}, "color must be one of"), ({"weight": 550}, "weight must be one of"),
    ({"position": "everywhere"}, "position must be one of"), ({"size_pct": 0.5}, "greater than or equal"), ({"size_pct": 9}, "less than or equal"),
    ({"opacity_pct": 5}, "greater than or equal"), ({"opacity_pct": 101}, "less than or equal"), ({"colour": "red"}, "Extra inputs"),
])
def test_a_style_outside_the_offered_choices_is_refused(style, message):
    with pytest.raises(ValidationError, match=message):
        request(channel_watermark="x", watermark_style=style)


def test_a_style_needs_text_and_text_stays_one_clean_line():
    with pytest.raises(ValidationError, match="needs the watermark text"):
        request(watermark_style={})
    with pytest.raises(ValidationError):
        request(channel_watermark="a<b")
    with pytest.raises(ValidationError):
        request(channel_watermark="x" * 41)
    assert wm.clean_text("  महाभारत   कथा ") == "महाभारत कथा" and wm.clean_text(None) == ""


def test_the_renderers_read_the_same_rules_the_contract_enforces_and_never_fail_on_an_old_style():
    for bad in ({"font": "comic-sans"}, {"weight": 551}, {"position": "nowhere"}):
        with pytest.raises(wm.WatermarkError):
            wm.Watermark("x", **bad)
    with pytest.raises(wm.WatermarkError):
        wm.Watermark("")
    assert wm.from_options(None, {"font": "anton"}) is None and wm.from_options("X", None) == wm.Watermark("X")
    assert wm.from_options("X", {"position": "moving", "size": "subtle"}) == wm.Watermark("X", position="moving")    # the first version's keys are ignored, not fatal
    assert wm.from_options("X", {"font": "nonsense"}) == wm.Watermark("X")                                           # an invalid style falls back to the defaults
    assert wm.for_request(request()) == (None, None) and wm.for_request(request(channel_watermark="Name")) == ("Name", None)
    text, style = wm.for_request(request(channel_watermark="Name", watermark_style={"color": "cyan"}))
    assert text == "Name" and style["color"] == "cyan" and style["font"] == "inter"


# --- the catalogue: every font, weight, colour is real ----------------------------------------------------------------

def test_the_catalogue_offers_the_popular_fonts_and_the_colours_the_videos_already_use():
    catalog = wm.catalog()
    assert [f["id"] for f in catalog["fonts"]] == list(choices.FONTS) and len(catalog["fonts"]) == 9
    assert {"Roboto", "Open Sans", "Montserrat", "Poppins", "Inter", "Oswald", "Playfair Display", "Bebas Neue", "Anton"} == {f["label"] for f in catalog["fonts"]}
    assert [f["id"] for f in catalog["fonts"] if f["one_weight"]] == ["bebas-neue", "anton"]
    assert [c["hex"] for c in catalog["colors"]][:4] == ["#f4f7ff", "#f3e7d0", "#b5c0d0", "#53e0ef"] and len(catalog["colors"]) == 9
    assert [w["label"] for w in catalog["weights"]] == ["Light", "Regular", "Medium", "Bold", "Extra bold"]
    assert catalog["positions"][-1] == "moving" and catalog["defaults"]["font"] == "inter" and catalog["defaults"]["opacity_pct"] == 45


def test_every_font_file_exists_with_its_licence_and_the_provenance_is_recorded():
    folder = wm.FONT_DIR
    for kind, source in wm._FONT_FILES.values():
        for path in (source.values() if kind == "static" else [source]):
            assert path.is_file() and path.stat().st_size < 1_000_000, path           # under the repository's 1 MB file limit
    for licence in ("Roboto", "OpenSans", "Montserrat", "Poppins", "Oswald", "PlayfairDisplay", "BebasNeue"):
        assert "SIL Open Font License" in (folder / f"{licence}-OFL.txt").read_text(encoding="utf-8")
    notes = (folder / "FONTS.md").read_text(encoding="utf-8")
    assert all(name in notes for name in ("Roboto-Variable.ttf", "Poppins-ExtraBold.ttf", "NotoSansDevanagari-Variable.ttf")) and "sha256" in notes


@pytest.mark.parametrize("font", list(choices.FONTS))
def test_every_font_renders_at_every_weight_and_the_weight_control_really_changes_the_ink(font):
    inks = {w: ink(wm.render_mark(wm.Watermark("Kahani Katha", font=font, weight=w), 1080)) for w, _ in choices.WEIGHTS}
    assert all(value > 0 for value in inks.values())
    if font in choices.FONTS_WITH_ONE_WEIGHT:
        assert len({round(v) for v in inks.values()}) == 1            # one weight: the control does not apply
    else:
        assert inks[800] > inks[300] * 1.12 and inks[700] > inks[400] > inks[300] * 0.95, inks


def test_the_fonts_are_genuinely_different_from_each_other():
    shapes = {font: wm.render_mark(wm.Watermark("Kahani Katha", font=font), 1080).size for font in choices.FONTS}
    assert len(set(shapes.values())) >= 8, shapes


def test_italic_is_a_real_slant_and_normal_text_is_not():
    def lean(italic):
        alpha = np.asarray(wm.render_mark(wm.Watermark("HIHIH", font="inter", weight=700, italic=italic, size_pct=6), 1080).getchannel("A")).astype(float)
        rows = alpha.shape[0]
        centre = lambda band: (alpha[band].sum(axis=0) * np.arange(alpha.shape[1])).sum() / max(alpha[band].sum(), 1)
        return centre(slice(0, rows // 3)) - centre(slice(2 * rows // 3, rows))
    assert abs(lean(False)) < 1.0 and lean(True) > 3.0                 # the top leans right of the bottom only when italic


@pytest.mark.parametrize("color", list(choices.COLORS))
def test_the_chosen_colour_is_the_colour_drawn_and_the_shadow_contrasts_with_it(color):
    picture = np.asarray(wm.render_mark(wm.Watermark("Kahani Katha", color=color, opacity_pct=100, size_pct=6), 1080))
    solid = picture[picture[..., 3] >= 250][:, :3]
    expected = np.array([int(choices.COLORS[color][1][i:i + 2], 16) for i in (1, 3, 5)])
    assert len(solid) > 50 and np.abs(solid.mean(axis=0) - expected).max() < 3
    faint = picture[(picture[..., 3] > 0) & (picture[..., 3] < 60)][:, :3]
    if len(faint):
        assert faint.mean() < 40 if color != "dark" else faint.mean() > 215          # a dark shadow behind light text, a light one behind the dark colour


def test_size_strength_and_script_behave():
    small, large = wm.render_mark(wm.Watermark("Kahani Katha", size_pct=1.8), 1080), wm.render_mark(wm.Watermark("Kahani Katha", size_pct=6), 1080)
    assert large.height > small.height * 2.5 and large.width > small.width * 2.5
    assert wm.render_mark(wm.Watermark("Kahani Katha"), 540).width * 1.7 < wm.render_mark(wm.Watermark("Kahani Katha"), 1080).width      # scales with the frame
    for percent in (15, 45, 100):
        alpha = np.asarray(wm.render_mark(wm.Watermark("Kahani Katha", opacity_pct=percent, size_pct=6), 1080).getchannel("A"))
        assert abs(int(alpha.max()) - round(255 * percent / 100)) <= 1                  # the strongest pixel is exactly the chosen strength
    hindi = wm.render_mark(wm.Watermark("महाभारत कथा", font="anton", weight=300), 1080)
    hindi_bold = wm.render_mark(wm.Watermark("महाभारत कथा", font="anton", weight=800), 1080)
    assert ink(hindi) > 0 and ink(hindi_bold) > ink(hindi) * 1.1                          # Devanagari uses its own font, so the weight control still works there


# --- placement inside the safe box -------------------------------------------------------------------------------------

@pytest.mark.parametrize("width,height", [(1080, 1920), (720, 1280), (1920, 1080)])
def test_every_position_stays_inside_the_safe_box(width, height):
    left, top, right, bottom = wm.safe_box(width, height)
    mark = (300, 50)
    for position in choices.POSITIONS:
        x, y = wm.anchor(position, width, height, *mark)
        assert left - 1 <= x and x + mark[0] <= right + 1 and top - 1 <= y and y + mark[1] <= bottom + 1, position
    assert wm.anchor("top-left", width, height, *mark)[0] < wm.anchor("top-center", width, height, *mark)[0] < wm.anchor("top-right", width, height, *mark)[0]
    assert wm.anchor("top-left", width, height, *mark)[1] < wm.anchor("middle-left", width, height, *mark)[1] < wm.anchor("bottom-left", width, height, *mark)[1]
    with pytest.raises(wm.WatermarkError):
        wm.anchor("nowhere", width, height, *mark)


def test_portrait_marks_stay_clear_of_the_platform_interface_and_the_story_captions():
    left, top, right, bottom = wm.safe_box(1080, 1920)
    assert top >= 0.10 * 1920 and 1920 - bottom >= 0.20 * 1920 and 1080 - right >= 0.12 * 1080
    assert bottom >= 1470 + 40                          # a bottom mark starts below the Story look's caption box (it ends at 1470 of 1920)


def test_moving_corners_use_a_different_corner_each_scene():
    mark = wm.Watermark("x", wm.MOVING)
    corners = [wm.position_for_scene(mark, i) for i in range(5)]
    assert corners[:4] == list(wm.CORNER_CYCLE) and corners[4] == corners[0] and len(set(corners[:4])) == 4
    assert wm.position_for_scene(wm.Watermark("x", position="middle"), 7) == "middle"


# --- drawing into real video -------------------------------------------------------------------------------------------

def make_video(path: Path, seconds=4, size="270x480"):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x203040:s={size}:r=30:d={seconds}", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)], check=True)


def frame_at(path: Path, second: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(second), "-i", str(path), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True, check=True).stdout
    return np.asarray(Image.open(io.BytesIO(raw)).convert("RGB")).astype(int)


def changed_box(a: np.ndarray, b: np.ndarray, threshold=24):
    rows, cols = np.where(np.abs(a - b).max(axis=2) > threshold)
    return (cols.min(), rows.min(), cols.max(), rows.max()) if len(rows) else None


@needs_ffmpeg
def test_apply_draws_the_mark_only_where_it_should_be_and_keeps_the_video_the_same_shape(tmp_path):
    source, marked = tmp_path / "s.mp4", tmp_path / "m.mp4"
    make_video(source)
    mark = wm.Watermark("Kahani Katha", "bottom-right", font="montserrat", color="amber", weight=800, size_pct=4.5, italic=True, opacity_pct=90)
    wm.apply(source, marked, mark)
    probe = lambda p: json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate,codec_name:format=duration", "-of", "json", str(p)], capture_output=True, text=True).stdout)
    assert probe(source)["streams"] == probe(marked)["streams"] and float(probe(marked)["format"]["duration"]) == pytest.approx(4.0, abs=0.1)
    picture = wm.render_mark(mark, 270)
    x, y = wm.anchor("bottom-right", 270, 480, *picture.size)
    box = changed_box(frame_at(source, 1.0), frame_at(marked, 1.0))
    assert box and x - 3 <= box[0] and box[2] <= x + picture.width + 3 and y - 3 <= box[1] and box[3] <= y + picture.height + 3
    drawn = frame_at(marked, 3.5)[y:y + picture.height, x:x + picture.width].reshape(-1, 3)
    assert drawn[:, 0].max() > 200                                           # amber (#ffc46b) over a dark blue: a strong red channel appears


@needs_ffmpeg
def test_moving_corners_change_corner_at_each_scene_boundary(tmp_path):
    source, marked = tmp_path / "s.mp4", tmp_path / "m.mp4"
    make_video(source, seconds=4)
    wm.apply(source, marked, wm.Watermark("Kahani Katha", wm.MOVING, size_pct=4.5, opacity_pct=90), windows=[(0, 2), (2, 4)])
    first, second = changed_box(frame_at(source, 0.5), frame_at(marked, 0.5)), changed_box(frame_at(source, 3.0), frame_at(marked, 3.0))
    assert first[2] < 270 / 2 and second[0] > 270 / 2 - 40 and first[1] < 480 / 2 and second[1] < 480 / 2      # top-left, then top-right


@needs_ffmpeg
@pytest.mark.parametrize("loop", [False, True])
def test_the_story_filter_graph_accepts_the_overlay_in_its_single_pass(tmp_path, loop):
    from tubeforge.rendering.shorts.story import story_video_filter
    source, out, plain = tmp_path / "clip.mp4", tmp_path / "scaled.mp4", tmp_path / "plain.mp4"
    make_video(source, seconds=3, size="360x640")
    mark = wm.Watermark("Kahani Katha", "top-left", size_pct=4.5, opacity_pct=90)
    png_path, size = wm.save_mark(mark, 270, tmp_path)
    graph = story_video_filter(270, 480, 90, loop) + ";" + wm.overlay_filter(mark, 270, 480, size, [(0, 3)], source="[v]", output="[vw]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-i", str(png_path), "-an", "-filter_complex", graph, "-map", "[vw]", "-c:v", "libx264", "-r", "30", str(out)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-an", "-filter_complex", story_video_filter(270, 480, 90, loop), "-map", "[v]", "-c:v", "libx264", "-r", "30", str(plain)], check=True)
    x, y = wm.anchor("top-left", 270, 480, *size)
    box = changed_box(frame_at(plain, 1.0), frame_at(out, 1.0))
    assert box and box[0] >= x - 3 and box[1] >= y - 3 and box[2] <= x + size[0] + 3
    if loop:
        assert changed_box(frame_at(plain, 2.9), frame_at(out, 2.9))            # the replayed opening frame carries it too


# --- the classic layout and the saved options --------------------------------------------------------------------------

def test_classic_layout_draws_the_chosen_look_and_keeps_the_old_name_without_one():
    from tests.test_reference_shorts import topic_data
    from tubeforge.rendering.shorts.layout import RenderOptions, SceneRenderer
    from tubeforge.rendering.shorts.schema import ShortsTopic
    topic = ShortsTopic.model_validate(topic_data())
    rgb = lambda image: np.asarray(image.convert("RGB")).astype(int)
    plain = SceneRenderer(topic).compose(1).image
    legacy = SceneRenderer(topic, options=RenderOptions(watermark="Kahani")).compose(1).image
    styled = SceneRenderer(topic, options=RenderOptions(watermark="Kahani", watermark_style={"position": "bottom-right", "font": "oswald", "color": "amber", "weight": 800, "italic": True, "size_pct": 4.5, "opacity_pct": 90})).compose(1).image
    assert changed_box(rgb(plain), rgb(legacy))[1] < 200                                       # the old place: the top margin
    box = changed_box(rgb(plain), rgb(styled))
    assert box[0] > 540 and box[1] > 1300                                                      # bottom right, inside the safe box
    assert SceneRenderer(topic, options=RenderOptions(watermark_style={"position": "middle"})).compose(1).image.tobytes() == plain.tobytes()   # no text, nothing drawn


def test_options_file_carries_the_whole_style_and_old_jobs_are_unchanged(tmp_path):
    from tubeforge.pipeline import reference_short
    from tubeforge.rendering.shorts.layout import RenderOptions
    reference_short.write_options(tmp_path, show_sources=False, watermark=None)
    assert reference_short.options_identity(tmp_path) == "none"
    reference_short.write_options(tmp_path, show_sources=False, watermark="Name")
    legacy_identity = reference_short.options_identity(tmp_path)
    assert reference_short.load_options(tmp_path) == RenderOptions(False, "Name") and reference_short.load_options(tmp_path).watermark_style is None
    style = choices.WatermarkStyle(position="middle", font="poppins", color="gold", weight=500, italic=True).model_dump()
    reference_short.write_options(tmp_path, show_sources=False, watermark="Name", watermark_style=style)
    assert reference_short.load_options(tmp_path).watermark_style == style
    assert reference_short.options_identity(tmp_path) != legacy_identity                       # a changed look is a different render


def test_the_orchestrator_snapshots_the_choice_when_the_job_is_set_up_and_hands_kahani_its_own_mark():
    from tubeforge.pipeline.orchestrator import PipelineOrchestrator
    source = (ROOT / "src" / "tubeforge" / "pipeline" / "orchestrator.py").read_text()
    assert "watermark_module.for_request(job.request)" in source and "watermark_style=mark_style" in source and "**self._watermark_arguments(job)" in source
    job = SimpleNamespace(request=request(channel_watermark="Katha", watermark_style={"font": "bebas-neue", "position": "moving"}))
    assert PipelineOrchestrator._watermark_for(job) == wm.Watermark("Katha", position="moving", font="bebas-neue")
    assert PipelineOrchestrator._watermark_for(SimpleNamespace(request=request())) is None
    assert PipelineOrchestrator._watermark_arguments(SimpleNamespace(request=request())) == {}                       # an older producer is called exactly as before
    assert PipelineOrchestrator._watermark_arguments(job) == {"watermark": wm.Watermark("Katha", position="moving", font="bebas-neue")}


# --- the API behind the Studio form ------------------------------------------------------------------------------------

def make_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from tubeforge.api.app import create_app
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    monkeypatch.setattr(rs, "_shared", rs.RuntimeSettings(tmp_path / "runtime-settings.json"))
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    return TestClient(create_app(settings)), db


def open_png(content: bytes) -> Image.Image:
    return Image.open(io.BytesIO(content))


def test_the_endpoints_need_login_and_serve_options_and_previews(tmp_path, monkeypatch):
    client, db = make_client(tmp_path, monkeypatch)
    with client:
        for path in ("/api/watermark/options", "/api/watermark/preview.png", "/api/watermark/sample.png"):
            assert client.get(path).status_code == 401
        client.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"})
        options = client.get("/api/watermark/options").json()
        assert options["channel_name"] is None and len(options["fonts"]) == 9 and len(options["colors"]) == 9 and options["positions"][-1] == "moving"
        runtime = client.app.state.runtime
        runtime.accounts.create("yt-1", platform="youtube", display_name="Kahani Katha", external_account_id=None, auth_type="manual_handoff",
                                credential_ciphertext=None, scopes=(), capabilities=())
        assert client.get("/api/watermark/options").json()["channel_name"] == "Kahani Katha"        # the default text
        params = {"text": "Kahani Katha", "position": "bottom-right", "font": "playfair-display", "color": "gold", "weight": 800, "size_pct": 4.5, "italic": "true", "opacity_pct": 90}
        frame = client.get("/api/watermark/preview.png", params=params)
        assert frame.status_code == 200 and frame.headers["content-type"] == "image/png" and frame.headers["cache-control"] == "no-store" and open_png(frame.content).size == (270, 480)
        bare = np.asarray(open_png(wm.preview_png(None)).convert("RGB")).astype(int)
        box = changed_box(bare, np.asarray(open_png(frame.content).convert("RGB")).astype(int))
        assert box and box[0] > 130 and box[1] > 300
        assert bare[10, 135, 0] > bare[10, 135, 2] and bare[10, 135, 0] < 150                      # the platform-bar zone is a translucent tint, not solid red
        sample = client.get("/api/watermark/sample.png", params=params)
        assert sample.status_code == 200 and open_png(sample.content).size == (540, 126)
        moving = open_png(client.get("/api/watermark/preview.png", params={"text": "K", "position": "moving"}).content).convert("RGB")
        assert changed_box(bare, np.asarray(moving).astype(int))[0] < 100                              # all four corners are shown
        for bad in ({"font": "comic"}, {"color": "pink"}, {"weight": 550}, {"position": "nowhere"}, {"size_pct": 99}, {"text": "a<b"}):
            assert client.get("/api/watermark/preview.png", params=bad).status_code == 422, bad
        page = client.get("/settings").text
        assert "watermarkPanel" not in page and "loadWatermark" not in page                          # no longer a Settings control
    db.dispose()


def studio_client(tmp_path):
    from fastapi.testclient import TestClient
    from test_api_workflow import _migrate
    from tubeforge.api.app import create_app
    from tubeforge.core.config import AppConfig, DatabaseConfig, Settings, VideoPresetConfig
    database = tmp_path / "wm.db"
    _migrate(database)
    settings = Settings(app=AppConfig(name="TubeForge test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{database}"))
    settings.pipeline.video_generation.presets["reference-short"] = VideoPresetConfig(
        duration_seconds=60, minimum_duration_seconds=30, maximum_duration_seconds=90, aspect_ratio="9:16", prompt_version="m6-content-v8")
    return TestClient(create_app(settings))


BRIEF = {"title": "Railway", "notes": ["Rotate keys"], "preset": "reference-short", "source_url": "https://example.com/a", "source_title": "A",
         "source_excerpt": "Railway told all users to rotate keys."}


def test_studio_creates_a_video_with_exactly_the_chosen_watermark_and_refuses_a_look_without_text(tmp_path):
    with studio_client(tmp_path) as client:
        jobs = client.app.state.runtime.jobs
        default = client.post("/api/videos", json=BRIEF)
        assert default.status_code == 201 and jobs.get(default.json()["id"]).request.watermark_style is None and jobs.get(default.json()["id"]).request.channel_watermark is None
        style = {"position": "moving", "font": "oswald", "color": "cyan", "weight": 500, "size_pct": 2.5, "italic": True, "opacity_pct": 60}
        made = client.post("/api/videos", json={**BRIEF, "channel_watermark": "Kahani Katha", "watermark_style": style})
        assert made.status_code == 201
        stored = jobs.get(made.json()["id"]).request
        assert stored.channel_watermark == "Kahani Katha" and stored.watermark_style == choices.WatermarkStyle(**style)
        assert client.post("/api/videos", json={**BRIEF, "watermark_style": style}).status_code == 422
        assert client.post("/api/videos", json={**BRIEF, "channel_watermark": "  ", "watermark_style": style}).status_code == 422
        assert client.post("/api/videos", json={**BRIEF, "channel_watermark": "x", "watermark_style": {**style, "font": "comic"}}).status_code == 422
        assert client.post("/api/videos", json={**BRIEF, "channel_watermark": "Name only"}).status_code == 201       # the older text-only box still works


def test_the_studio_page_has_the_watermark_fields_off_by_default_and_the_submit_sends_the_style(tmp_path):
    with studio_client(tmp_path) as client:
        page = client.get("/").text
    assert 'id="wmFields"' in page and "Add a watermark to this video" in page and "__WATERMARK_FIELDS__" not in page
    assert "Channel name on the video (optional)" not in page and page.count('name="channel_watermark"') == 1
    assert 'id="wmOn" name="wm_on">' in page and 'id="wmOn" name="wm_on" checked' not in page            # off by default
    assert "watermark_style:window.watermarkStyle?window.watermarkStyle(submittedForm):null" in page and "window.restoreWatermark" in page
    for control in ("wmFont", "wmColors", "wmWeight", "wmSize", "wmOpacity", "wmItalic", "wmGrid", "wmUseChannel", "wmFrame", "wmSample"):
        assert f'id="{control}"' in page, control


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required to check the page script")
def test_the_studio_watermark_script_is_valid_javascript(tmp_path):
    from tubeforge.api.watermark_ui import STUDIO_SCRIPT
    script = STUDIO_SCRIPT.removeprefix("<script>").removesuffix("</script>")
    path = tmp_path / "wm.js"
    path.write_text(script, encoding="utf-8")
    result = subprocess.run(["node", "--check", str(path)], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_the_channel_name_is_the_default_accounts_name_and_skips_disabled_ones():
    from tubeforge.api.watermark_ui import channel_name
    account = lambda name, platform="youtube", default=False, disabled=False: SimpleNamespace(display_name=name, platform=platform, is_default=default, disabled=disabled)
    runtime = lambda *items: SimpleNamespace(accounts=SimpleNamespace(list=lambda: list(items)))
    assert channel_name(runtime()) is None
    assert channel_name(runtime(account("Insta", "instagram"), account("Old", disabled=True))) is None
    assert channel_name(runtime(account("Zeta"), account("Alpha"))) == "Alpha"
    assert channel_name(runtime(account("Zeta", default=True), account("Alpha"))) == "Zeta"
    assert channel_name(runtime(account("  महाभारत   कथा "))) == "महाभारत कथा" and len(channel_name(runtime(account("x" * 90)))) == 40
    broken = SimpleNamespace(accounts=SimpleNamespace(list=lambda: (_ for _ in ()).throw(RuntimeError("db"))))
    assert channel_name(broken) is None


# --- the pipelines ----------------------------------------------------------------------------------------------------

@needs_ffmpeg
def test_kahani_draws_the_jobs_watermark_only_when_it_has_one(tmp_path):
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    plain = kahani_short.produce(plan, tmp_path / "plain", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480)
    mark = wm.Watermark("Kahani Katha", "bottom-left", font="poppins", color="cream", weight=800, size_pct=4.5, opacity_pct=90)
    marked = kahani_short.produce(plan, tmp_path / "marked", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480, watermark=mark)
    picture = wm.render_mark(mark, 270)
    x, y = wm.anchor("bottom-left", 270, 480, *picture.size)
    box = changed_box(frame_at(plain.final, 1.5), frame_at(marked.final, 1.5), threshold=30)
    assert box and x - 4 <= box[0] and box[2] <= x + picture.width + 4 and y - 4 <= box[1] and box[3] <= y + picture.height + 4
    assert marked.report["lufs"] == pytest.approx(plain.report["lufs"], abs=0.3)                      # the picture changed, the sound did not
    probe = lambda p: subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height", "-of", "compact", str(p)], capture_output=True, text=True).stdout
    assert probe(plain.final) == probe(marked.final)


def test_docu_applies_the_mark_to_the_silent_film_with_scene_windows(tmp_path, monkeypatch):
    from tests.test_docu_pipeline import make_plan
    from tubeforge.docu import images, run
    plan = make_plan(scenes_per_chapter=2, chapters=2)
    seen = {}
    monkeypatch.setattr(wm, "apply", lambda source, destination, mark, **kw: (seen.update(mark=mark, windows=kw["windows"], name=source.name), destination.write_bytes(b"marked"))[1])

    def runner(cmd):
        Path(cmd[-1]).write_bytes(b"v" * 4096)

    out = run.run(plan, tmp_path, provider=images.PlaceholderProvider(), tts=lambda t, v: (np.full(int(24000 * 0.1 * len(t.split())), 0.1, np.float32), 24000),
                  resample=lambda x, a, b: np.repeat(x, b // a), master=lambda raw, final: (final.write_bytes(raw.read_bytes()), {})[1],
                  allow_placeholders=True, runner=runner, size=(1080, 1920), captions=False, minimum=10, maximum=300, watermark=wm.Watermark("Docu", wm.MOVING))
    assert seen["name"] == "silent.mp4" and seen["mark"].position == wm.MOVING and len(seen["windows"]) == 4
    starts = [w[0] for w in seen["windows"]]
    assert starts == sorted(starts) and seen["windows"][0][0] >= 0 and all(a[1] == b[0] for a, b in zip(seen["windows"], seen["windows"][1:]))
    assert out.final.exists()
