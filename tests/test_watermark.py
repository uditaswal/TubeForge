"""The watermark (docs/watermark.md): off by default, the channel name as its default text, operator-chosen place and wording, safe-zone placement."""
import io
import json
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image

from tubeforge.media import watermark as wm

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")


@pytest.fixture
def store(tmp_path):
    return wm.ConfigStore(tmp_path / "watermark.json")


# --- off by default; the channel name as the default text --------------------------------------------------------------

def test_it_is_off_by_default_and_a_missing_or_damaged_file_never_breaks_a_render(store, tmp_path):
    assert store.load() == wm.WatermarkConfig() and not store.load().enabled and wm.resolve(store=store) is None
    store.path.write_text("{not json")
    assert wm.resolve(store=store) is None
    store.path.write_text(json.dumps({"enabled": True, "text": "", "position": "top-left", "size": "subtle"}))   # enabled without text is invalid
    assert not store.load().enabled


def test_resolve_follows_the_switch_and_a_videos_own_text(store):
    assert wm.resolve("My Channel", store=store) == wm.Watermark("My Channel", wm.DEFAULT_POSITION, "subtle")   # a typed name still shows, small, default place
    store.save(wm.WatermarkConfig(True, "Kahani Katha", "bottom-right", "normal"), "operator")
    assert wm.resolve(store=store) == wm.Watermark("Kahani Katha", "bottom-right", "normal")
    assert wm.resolve("Other", store=store) == wm.Watermark("Other", "bottom-right", "normal")                 # the video's text wins, the place stays
    store.save(wm.WatermarkConfig(False, "Kahani Katha", "bottom-right", "normal"), "operator")
    assert wm.resolve(store=store) is None                                                                       # switched off again


def test_for_options_keeps_the_old_look_when_the_switch_is_off(store):
    assert wm.for_options(None, store=store) == (None, None)
    assert wm.for_options("Name", store=store) == ("Name", None)              # no style: the classic layout keeps its old top-margin name
    store.save(wm.WatermarkConfig(True, "Saved", "moving", "subtle"), "operator")
    assert wm.for_options(None, store=store) == ("Saved", {"position": "moving", "size": "subtle"})
    assert wm.for_options("Mine", store=store) == ("Mine", {"position": "moving", "size": "subtle"})
    assert wm.from_options(None, {"position": "middle"}) is None and wm.from_options("X", None) == wm.Watermark("X")


@pytest.mark.parametrize("config,message", [
    (wm.WatermarkConfig(True, "", "top-left", "subtle"), "turning the watermark on"),
    (wm.WatermarkConfig(False, "x" * 41, "top-left", "subtle"), "at most 40"),
    (wm.WatermarkConfig(False, "a<b", "top-left", "subtle"), "angle brackets"),
    (wm.WatermarkConfig(False, "ok", "everywhere", "subtle"), "position must be"),
    (wm.WatermarkConfig(False, "ok", "top-left", "huge"), "size must be"),
])
def test_validation_says_what_is_wrong(store, config, message):
    with pytest.raises(wm.WatermarkError, match=message):
        store.save(config, "operator")
    assert not store.path.exists()


def test_save_records_who_changed_it_keeps_a_bounded_history_and_leaves_no_temporary_file(store):
    for number in range(25):
        saved = store.save(wm.WatermarkConfig(number % 2 == 0, f"Name {number}", "top-right", "subtle"), f"user{number}")
    assert saved.updated_by == "user24" and len(saved.history) == wm.HISTORY and saved.history[0]["text"] == "Name 24"
    again = store.load()
    assert again.text == "Name 24" and again.history[0]["by"] == "user24" and again.enabled
    assert [p.name for p in store.path.parent.iterdir()] == ["watermark.json"]
    assert wm.clean_text("  महाभारत   कथा ") == "महाभारत कथा"


# --- placement inside the safe box -------------------------------------------------------------------------------------

@pytest.mark.parametrize("width,height", [(1080, 1920), (720, 1280), (1920, 1080)])
def test_every_position_stays_inside_the_safe_box(width, height):
    left, top, right, bottom = wm.safe_box(width, height)
    mark = (300, 50)
    for position in wm.POSITIONS:
        x, y = wm.anchor(position, width, height, *mark)
        assert left - 1 <= x and x + mark[0] <= right + 1 and top - 1 <= y and y + mark[1] <= bottom + 1, position
    assert wm.anchor("top-left", width, height, *mark)[0] < wm.anchor("top-center", width, height, *mark)[0] < wm.anchor("top-right", width, height, *mark)[0]
    assert wm.anchor("top-left", width, height, *mark)[1] < wm.anchor("middle-left", width, height, *mark)[1] < wm.anchor("bottom-left", width, height, *mark)[1]
    with pytest.raises(wm.WatermarkError):
        wm.anchor("nowhere", width, height, *mark)


def test_portrait_marks_stay_clear_of_the_platform_top_bar_title_area_and_button_column():
    left, top, right, bottom = wm.safe_box(1080, 1920)
    assert top >= 0.10 * 1920 and 1920 - bottom >= 0.20 * 1920 and 1080 - right >= 0.12 * 1080
    assert bottom >= 1470 / 1920 * 1920 + 40            # a bottom mark starts below the Story look's caption box (it ends at 1470 of 1920)


def test_moving_corners_use_a_different_corner_each_scene():
    mark = wm.Watermark("x", wm.MOVING)
    corners = [wm.position_for_scene(mark, i) for i in range(5)]
    assert corners[:4] == list(wm.CORNER_CYCLE) and corners[4] == corners[0] and len(set(corners[:4])) == 4
    assert wm.position_for_scene(wm.Watermark("x", "middle"), 7) == "middle"


# --- the picture of the text -------------------------------------------------------------------------------------------

def test_the_mark_is_soft_scales_with_the_frame_and_shapes_hindi():
    small, large = wm.render_mark(wm.Watermark("Kahani Katha"), 540), wm.render_mark(wm.Watermark("Kahani Katha"), 1080)
    assert large.width > small.width * 1.7 and small.mode == "RGBA"
    alpha = np.asarray(wm.render_mark(wm.Watermark("Kahani Katha", size="subtle"), 1080))[..., 3]
    strong = np.asarray(wm.render_mark(wm.Watermark("Kahani Katha", size="normal"), 1080))[..., 3]
    assert 0.35 * 255 <= alpha.max() <= 0.45 * 255 and strong.max() > alpha.max()                 # subtle is faint, normal is stronger
    hindi = wm.render_mark(wm.Watermark("महाभारत कथा"), 1080)
    assert np.asarray(hindi)[..., 3].max() > 80 and hindi.width > 100                              # Devanagari renders (shaped), not empty boxes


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
    mark = wm.Watermark("Kahani Katha", "bottom-right", "normal")
    wm.apply(source, marked, mark)
    probe = lambda p: json.loads(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate,codec_name:format=duration", "-of", "json", str(p)], capture_output=True, text=True).stdout)
    assert probe(source)["streams"] == probe(marked)["streams"] and float(probe(marked)["format"]["duration"]) == pytest.approx(4.0, abs=0.1)
    picture = wm.render_mark(mark, 270)
    x, y = wm.anchor("bottom-right", 270, 480, *picture.size)
    box = changed_box(frame_at(source, 1.0), frame_at(marked, 1.0))
    assert box and x - 3 <= box[0] and box[2] <= x + picture.width + 3 and y - 3 <= box[1] and box[3] <= y + picture.height + 3
    assert frame_at(marked, 3.5)[y + picture.height // 2, x:x + picture.width].max() > 60            # still there at the end


@needs_ffmpeg
def test_moving_corners_change_corner_at_each_scene_boundary(tmp_path):
    source, marked = tmp_path / "s.mp4", tmp_path / "m.mp4"
    make_video(source, seconds=4)
    mark = wm.Watermark("Kahani Katha", wm.MOVING, "normal")
    wm.apply(source, marked, mark, windows=[(0, 2), (2, 4)])
    first, second = changed_box(frame_at(source, 0.5), frame_at(marked, 0.5)), changed_box(frame_at(source, 3.0), frame_at(marked, 3.0))
    assert first[2] < 270 / 2 and second[0] > 270 / 2 - 40 and first[1] < 480 / 2 and second[1] < 480 / 2      # top-left, then top-right


@needs_ffmpeg
@pytest.mark.parametrize("loop", [False, True])
def test_the_story_filter_graph_accepts_the_overlay_in_its_single_pass(tmp_path, loop):
    from tubeforge.rendering.shorts.story import story_video_filter
    source, out = tmp_path / "clip.mp4", tmp_path / "scaled.mp4"
    make_video(source, seconds=3, size="360x640")
    mark = wm.Watermark("Kahani Katha", "top-left", "normal")
    png, size = wm.save_mark(mark, 270, tmp_path)
    graph = story_video_filter(270, 480, 90, loop) + ";" + wm.overlay_filter(mark, 270, 480, size, [(0, 3)], source="[v]", output="[vw]")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-i", str(png), "-an", "-filter_complex", graph, "-map", "[vw]", "-c:v", "libx264", "-r", "30", str(out)], check=True)
    plain = tmp_path / "plain.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(source), "-an", "-filter_complex", story_video_filter(270, 480, 90, loop), "-map", "[v]", "-c:v", "libx264", "-r", "30", str(plain)], check=True)
    x, y = wm.anchor("top-left", 270, 480, *size)
    box = changed_box(frame_at(plain, 1.0), frame_at(out, 1.0))
    assert box and box[0] >= x - 3 and box[1] >= y - 3 and box[2] <= x + size[0] + 3
    if loop:
        assert changed_box(frame_at(plain, 2.9), frame_at(out, 2.9))            # the replayed opening frame carries it too


# --- the classic layout and the saved options --------------------------------------------------------------------------

def test_classic_layout_draws_where_the_style_says_and_keeps_the_old_name_without_one():
    from tests.test_reference_shorts import topic_data
    from tubeforge.rendering.shorts.layout import RenderOptions, SceneRenderer
    from tubeforge.rendering.shorts.schema import ShortsTopic
    topic = ShortsTopic.model_validate(topic_data())
    plain = SceneRenderer(topic).compose(1).image
    legacy = SceneRenderer(topic, options=RenderOptions(watermark="Kahani")).compose(1).image
    styled = SceneRenderer(topic, options=RenderOptions(watermark="Kahani", watermark_style={"position": "bottom-right", "size": "normal"})).compose(1).image
    assert changed_box(np.asarray(plain.convert("RGB")).astype(int), np.asarray(legacy.convert("RGB")).astype(int))[1] < 200          # the old place: the top margin
    box = changed_box(np.asarray(plain.convert("RGB")).astype(int), np.asarray(styled.convert("RGB")).astype(int))
    assert box[0] > 540 and box[1] > 1300                                                                                              # bottom right, inside the safe box
    assert SceneRenderer(topic, options=RenderOptions(watermark_style={"position": "middle"})).compose(1).image.tobytes() == plain.tobytes()   # no text, nothing drawn


def test_options_file_carries_the_style_and_old_jobs_are_unchanged(tmp_path):
    from tubeforge.pipeline import reference_short
    from tubeforge.rendering.shorts.layout import RenderOptions
    reference_short.write_options(tmp_path, show_sources=False, watermark=None)
    assert reference_short.options_identity(tmp_path) == "none"
    reference_short.write_options(tmp_path, show_sources=False, watermark="Name")
    legacy_identity = reference_short.options_identity(tmp_path)
    assert reference_short.load_options(tmp_path) == RenderOptions(False, "Name") and reference_short.load_options(tmp_path).watermark_style is None
    reference_short.write_options(tmp_path, show_sources=False, watermark="Name", watermark_style={"position": "middle", "size": "subtle"})
    assert reference_short.load_options(tmp_path).watermark_style == {"position": "middle", "size": "subtle"}
    assert reference_short.options_identity(tmp_path) != legacy_identity                       # a changed placement is a different render


def test_the_orchestrator_snapshots_the_choice_when_the_job_is_set_up():
    source = (Path(__file__).resolve().parents[1] / "src" / "tubeforge" / "pipeline" / "orchestrator.py").read_text()
    assert "watermark_module.for_options(job.request.channel_watermark)" in source and "watermark_style=mark_style" in source


# --- the Settings panel and API ----------------------------------------------------------------------------------------

def make_client(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from tubeforge.api.app import create_app
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database
    monkeypatch.setattr(rs, "_shared", rs.RuntimeSettings(tmp_path / "runtime-settings.json"))
    monkeypatch.delenv("TUBEFORGE_WATERMARK_CONFIG", raising=False)
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    return TestClient(create_app(settings)), db


def test_the_api_needs_login_and_csrf_defaults_to_off_and_round_trips(tmp_path, monkeypatch):
    client, db = make_client(tmp_path, monkeypatch)
    with client:
        assert client.get("/api/watermark").status_code == 401 and client.get("/api/watermark/preview.png").status_code == 401
        client.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"})
        info = client.get("/api/watermark").json()
        assert info["config"]["enabled"] is False and info["config"]["position"] == "top-left" and info["config"]["size"] == "subtle"
        assert info["channel_name"] is None and info["positions"][-1] == "moving" and info["sizes"] == ["subtle", "normal"]
        body = {"enabled": True, "text": "Kahani Katha", "position": "moving", "size": "normal"}
        assert client.put("/api/watermark", json=body).status_code == 403                               # no CSRF token
        client.headers["x-csrf-token"] = client.cookies["tubeforge_csrf"]
        assert client.put("/api/watermark", json={**body, "text": ""}).status_code == 422               # on without text
        assert client.put("/api/watermark", json={**body, "position": "everywhere"}).status_code == 422
        assert client.put("/api/watermark", json={**body, "x": 1}).status_code == 422
        saved = client.put("/api/watermark", json=body).json()
        assert saved["config"]["enabled"] and saved["config"]["updated_by"] == "operator" and saved["history"][0]["text"] == "Kahani Katha"
        assert wm.resolve() == wm.Watermark("Kahani Katha", wm.MOVING, "normal")                          # the workers read the same file
        assert client.get("/api/watermark").json()["config"]["text"] == "Kahani Katha"
        page = client.get("/settings").text
        assert 'id="watermarkPanel"' in page and "Use channel name" in page and "loadWatermark()" in page and "off by default" in page
    db.dispose()


def test_the_preview_is_a_portrait_png_that_shows_the_mark_and_rejects_bad_input(tmp_path, monkeypatch):
    client, db = make_client(tmp_path, monkeypatch)
    with client:
        client.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"})
        answer = client.get("/api/watermark/preview.png", params={"text": "Kahani Katha", "position": "bottom-right", "size": "normal"})
        assert answer.status_code == 200 and answer.headers["content-type"] == "image/png" and answer.headers["cache-control"] == "no-store"
        image = Image.open(io.BytesIO(answer.content))
        assert image.size == (270, 480)
        bare = Image.open(io.BytesIO(wm.preview_png(None))).convert("RGB")
        box = changed_box(np.asarray(bare).astype(int), np.asarray(image.convert("RGB")).astype(int))
        assert box and box[0] > 130 and box[1] > 300
        pixels = np.asarray(Image.open(io.BytesIO(wm.preview_png(None))).convert("RGB")).astype(int)
        assert pixels[10, 135, 0] > pixels[10, 135, 2] and pixels[10, 135, 0] < 150           # the platform-bar zone is a translucent tint, not solid red
        moving = Image.open(io.BytesIO(client.get("/api/watermark/preview.png", params={"text": "K", "position": "moving"}).content)).convert("RGB")
        assert changed_box(np.asarray(bare).astype(int), np.asarray(moving).astype(int))[0] < 100            # all four corners are shown
        assert client.get("/api/watermark/preview.png", params={"position": "nowhere"}).status_code == 422
        assert client.get("/api/watermark/preview.png", params={"text": "a<b"}).status_code == 422
    db.dispose()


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
def test_kahani_draws_the_watermark_only_when_it_resolves_one(tmp_path, monkeypatch):
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    monkeypatch.setattr(wm, "resolve", lambda *a, **k: None)
    plain = kahani_short.produce(plan, tmp_path / "plain", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480)
    monkeypatch.setattr(wm, "resolve", lambda *a, **k: wm.Watermark("Kahani Katha", "bottom-left", "normal"))
    marked = kahani_short.produce(plan, tmp_path / "marked", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480)
    picture = wm.render_mark(wm.Watermark("Kahani Katha", "bottom-left", "normal"), 270)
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
