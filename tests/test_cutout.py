"""Cut-out renderer: library build from a keyed sheet, asset lookups, plan-driven scene setup, a short real render, and the reel beat cues."""
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from tubeforge.media import delivery
from tubeforge.media.word_timing import AlignedWord
from tubeforge.pipeline import kahani_short
from tubeforge.pipeline.kahani_short import RenderPlan, SceneTiming
from tubeforge.rendering.cutout import library_build, stage
from tubeforge.rendering.cutout.library import Library
from tubeforge.rendering.cutout.renderer import CutoutError, CutoutRenderer
from tubeforge.rendering.kahani import captions
from tubeforge.rendering.kahani.schema import KahaniPlan

PLAN = Path(__file__).parent / "fixtures" / "scripts" / "kahani_sanjeevani.json"
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")
SKIN, ROCK = (214, 150, 96), (60, 110, 60)


def _sheet(path: Path, with_rock_in: int | None = 5) -> None:
    """A 3x2 sheet on flat green: a skin-coloured figure per cell (the last carries a rock-green slab above it)."""
    image = Image.new("RGB", (1536, 1024), (0, 255, 0))
    draw = ImageDraw.Draw(image)
    for index in range(6):
        col, row = index % 3, index // 3
        x, y = 140 + col * 512, 90 + row * 512
        draw.rectangle((x + 60, y + 120, x + 160, y + 330), fill=SKIN)
        draw.ellipse((x + 70, y + 40, x + 150, y + 120), fill=SKIN)
        if index == with_rock_in:
            draw.polygon([(x + 0, y + 110), (x + 110, y - 40), (x + 220, y + 110)], fill=ROCK)
    image.save(path)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("lib")
    raw = root / "raw"
    raw.mkdir()
    for name in ("sheet-hanuman", "sheet-rama-lakshmana", "sheet-jambavan"):
        _sheet(raw / f"{name}.png", with_rock_in=5 if name == "sheet-hanuman" else None)
    for name in ("sheet-backgrounds", "sheet-backgrounds-1"):
        panels = Image.new("RGB", (4 * 300, 500))
        for i in range(4):
            ImageDraw.Draw(panels).rectangle((i * 300, 0, i * 300 + 299, 499), fill=(30 + 40 * i, 60, 120 - 20 * i))
        panels.save(raw / f"{name}.png")
    library = root / "library"
    return library, library_build.build(raw, library)


def test_the_sheets_become_named_cut_outs_with_a_manifest(built):
    library, manifest = built
    assert set(manifest["characters"]) == {"hanuman", "rama", "lakshmana", "jambavan", "vanara"}
    assert {"stand", "point", "kneel", "crouch_lift", "raise_mountain", "fly_mountain", "fly"} <= set(manifest["characters"]["hanuman"])
    assert manifest["characters"]["rama"]["lie"]["eyes"] == "closed" and manifest["characters"]["hanuman"]["stand"]["eyes"] == "open"
    assert set(manifest["backgrounds"]) == {"fort-night", "field-night", "road-dawn", "hill-dawn", "field-dawn", "hill-night", "road-night", "hill-day"}
    picture = Image.open(library / manifest["characters"]["hanuman"]["stand"]["file"])
    assert picture.mode == "RGBA" and picture.getpixel((2, 2))[3] == 0                       # keyed: the corner is transparent
    centre = picture.getpixel((picture.width // 2, picture.height // 2))
    assert centre[3] == 255 and abs(centre[0] - SKIN[0]) < 12                                # and the figure is opaque and unspilled


def test_stripping_the_mountain_keeps_the_figure_and_drops_the_rock(built):
    library, manifest = built
    with_rock = np.asarray(Image.open(library / manifest["characters"]["hanuman"]["fly_mountain"]["file"]))
    without = np.asarray(Image.open(library / manifest["characters"]["hanuman"]["fly"]["file"]))
    assert without.shape[0] < with_rock.shape[0]                                              # the rock made it taller
    opaque = without[..., 3] > 127
    assert opaque.sum() > 0.5 * ((with_rock[..., 3] > 127).sum() - 20000)
    import cv2
    interior = cv2.erode(opaque.astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    assert not ((without[..., 1].astype(int) + 6 >= without[..., 0].astype(int)) & interior).any()   # no rock-green is left inside the figure


def test_lookups_fall_back_instead_of_failing(built):
    library = Library(built[0])
    assert library.pose("hanuman", "raise_sword").pose == "point"                              # no sword in the library: nearest pose
    assert library.pose("rama", "point").pose == "stand"
    assert library.pose("soldier", "stand").character == "soldier" and library.pose("soldier", "stand").pose == "stand"   # generic soldier -> vanara art
    assert library.pose("nobody", "stand") is None
    assert library.background_key("palace", "night") == "fort-night" and library.background_key("hill", "day") == "hill-day"
    assert library.background_key("road", "day").startswith("road-")                         # nearest time of day for that place


def _plan():
    return KahaniPlan.model_validate(json.loads(PLAN.read_text(encoding="utf-8")))


def test_the_plan_chooses_art_and_modes_without_help(built):
    library = Library(built[0])
    plan, state = _plan(), stage.SceneState()
    setups = [stage.build_setup(i, scene, 6.0, library, state, []) for i, scene in enumerate(plan.scenes)]
    assert [s.mode for s in setups] == ["idle", "idle", "idle", "fly", "idle", "lift", "idle", "fly"]
    assert [[l.pose.character for l in s.layers] for s in setups][1] == ["rama", "lakshmana"] and setups[1].lying           # scene 2: both lie on the field
    assert [l.pose.character for l in setups[2].layers] == ["jambavan", "hanuman"]                                          # the named character is the one shown
    assert [l.pose.pose for l in setups[3].layers] == ["fly"] and [l.pose.pose for l in setups[7].layers] == ["fly_mountain"]   # carried only after the lift
    assert state.carrying and all(l.pose.character == "hanuman" for l in setups[5].layers)
    left = next(l for l in setups[2].layers if l.pose.character == "jambavan")
    assert left.x < stage.W / 2                                                                                              # the plan's left stays on the left


@needs_ffmpeg
def test_a_short_real_render_has_captions_and_a_report(tmp_path):
    library = _library_with(tmp_path / "lib", native_fly=True).root
    plan = _plan()
    timings = tuple(SceneTiming(i, i * 0.25, (i + 1) * 0.25, i * 0.25 + 0.02, (i + 1) * 0.25 - 0.02) for i in range(len(plan.scenes)))
    words = tuple(AlignedWord("हनुमान", i * 0.25 + 0.03, i * 0.25 + 0.2, i, "estimate") for i in range(len(plan.scenes)))
    chunks = tuple(captions.Chunk((captions.CaptionWord("हनुमान", i * 0.25 + 0.03, i * 0.25 + 0.2, True, i),)) for i in range(len(plan.scenes)))
    out = tmp_path / "silent.mp4"
    renderer = CutoutRenderer(library)
    renderer(RenderPlan(plan, timings, words, chunks, 2.0, 270, 480, 30), out)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=width,height,duration", "-of", "json", str(out)], capture_output=True, text=True, check=True)
    stream = json.loads(probe.stdout)["streams"][0]
    assert (stream["width"], stream["height"]) == (270, 480) and float(stream["duration"]) == pytest.approx(2.0, abs=0.15)
    report = json.loads((tmp_path / "cutout-report.json").read_text())
    assert report["missing_characters"] == [] and len(report["scenes"]) == 8
    assert all(u["eyes"] == "open" for s in report["scenes"] for u in s["used"] if u["pose"] != "lie")


def test_a_character_the_library_lacks_is_reported_not_silently_dropped(built, tmp_path):
    trimmed = tmp_path / "lib"
    shutil.copytree(built[0], trimmed)
    manifest = json.loads((trimmed / "manifest.json").read_text())
    del manifest["characters"]["lakshmana"]
    (trimmed / "manifest.json").write_text(json.dumps(manifest))
    plan = _plan()
    timings = tuple(SceneTiming(i, i, i + 1, i, i + 1) for i in range(len(plan.scenes)))
    with pytest.raises(CutoutError, match="lakshmana"):
        CutoutRenderer(trimmed)(RenderPlan(plan, timings, (), (), 8.0, 270, 480, 30), tmp_path / "x.mp4")


# --- reel beat cues ------------------------------------------------------------------------------------------------------

def _words(plan, timings):
    out = []
    for timing, scene in zip(timings, plan.scenes):
        for n, beat in enumerate(scene.beats):
            out.append(AlignedWord(beat.at_word, timing.start + 0.5 + 0.4 * n, timing.start + 0.8 + 0.4 * n, timing.index, "estimate"))
    return out


def test_beats_become_quiet_licensed_cues_on_their_words():
    plan = _plan()
    timings = [SceneTiming(i, i * 6.0, (i + 1) * 6.0, i * 6.0, (i + 1) * 6.0) for i in range(len(plan.scenes))]
    events = kahani_short.beat_cue_events(plan, timings, _words(plan, timings), last_s=45.0)
    assert events and all(e["cue"] in set(kahani_short.BEAT_CUES.values()) | {"whoosh-cinematic"} for e in events)
    assert any(e["reason"] == "journey scene" for e in events)                                # the flight opens with a whoosh
    times = [e["at_seconds"] for e in events]
    assert times == sorted(times) and max(times) <= 45.0
    assert all(b - a >= kahani_short.BEAT_CUE_MIN_GAP_S - 1e-9 for a, b in zip(times, times[1:]))
    assert kahani_short.beat_cue_events(plan, timings, _words(plan, timings), last_s=0.1) == []   # nothing may land in the closing


@needs_ffmpeg
def test_cues_are_placed_and_eased_under_the_voice():
    voice = np.zeros(48000 * 4, np.float32)
    voice[48000:48000 * 3] = 0.3 * np.sin(np.arange(48000 * 2) * 0.05)                          # speech from 1 s to 3 s
    events = [{"at_seconds": 0.4, "cue": "impact-bass-1"}, {"at_seconds": 1.6, "cue": "chime"}]
    effects = kahani_short.place_beat_cues(events, voice, ffmpeg="ffmpeg", cancelled=lambda: False)
    assert effects.shape == voice.shape and np.max(np.abs(effects[: 48000])) > 0.02             # the cue in the silence is audible
    assert np.max(np.abs(effects)) <= kahani_short.BEAT_CUE_PEAK + 1e-6
    assert delivery.REEL.beat_cues and not delivery.STANDARD.beat_cues


@pytest.mark.parametrize("size", [(300, 500), (270, 480), (540, 724), (1100, 1000)])
def test_the_camera_never_leaves_the_background(size):
    """Tall narrow panels used to leave black bars at the side when zoomed; every corner of every crop must be picture."""
    picture = Image.new("RGB", size, (200, 120, 40))
    background = stage.cover(picture)
    for zoom in (1.0, 1.1, 1.15):
        for pan in (0.0, 0.5, 1.0):
            for tilt in (0.0, 0.55, 1.0):
                frame = stage.camera(background, zoom, pan, tilt)
                assert all(frame.getpixel(point)[:3] == (200, 120, 40) for point in ((0, 0), (stage.W - 1, 0), (0, stage.H - 1), (stage.W - 1, stage.H - 1)))


# --- picture checks ------------------------------------------------------------------------------------------------------
import copy

from tubeforge.rendering.cutout import qa


def _library_with(tmp_path, *, native_fly: bool, edit=None):
    raw = tmp_path / "raw"
    raw.mkdir(parents=True)
    for name in ("sheet-hanuman", "sheet-rama-lakshmana", "sheet-jambavan"):
        _sheet(raw / f"{name}.png", with_rock_in=5 if name == "sheet-hanuman" else None)
    if native_fly:
        _sheet(raw / "sheet-hanuman-extra.png", with_rock_in=None)
    for name in ("sheet-backgrounds", "sheet-backgrounds-1"):
        panels = Image.new("RGB", (4 * 300, 500), (40, 70, 110))
        panels.save(raw / f"{name}.png")
    library = tmp_path / "library"
    library_build.build(raw, library)
    if edit:
        manifest = json.loads((library / "manifest.json").read_text())
        edit(manifest)
        (library / "manifest.json").write_text(json.dumps(manifest))
    return Library(library)


def _findings(library, plan_edit=None, setup_edit=None):
    data = json.loads(PLAN.read_text(encoding="utf-8"))
    if plan_edit:
        plan_edit(data)
    plan, state = KahaniPlan.model_validate(data), stage.SceneState()
    setups = [stage.build_setup(i, scene, 6.0, library, state, []) for i, scene in enumerate(plan.scenes)]
    if setup_edit:
        setup_edit(setups)
    return qa.check_plan(plan, setups, library)


def codes(findings, level=None):
    return {(f.code, f.scene) for f in findings if level in (None, f.level)}


def test_a_flight_cut_from_a_carrying_pose_is_an_error_until_a_native_one_exists(tmp_path):
    derived = _library_with(tmp_path / "a", native_fly=False)
    assert derived.manifest["characters"]["hanuman"]["fly"]["needs_native"] is True
    assert ("hand-posed-for-missing-prop", 4) in codes(_findings(derived), qa.ERROR)             # scene 4: the empty-handed flight
    native = _library_with(tmp_path / "b", native_fly=True)
    assert native.manifest["characters"]["hanuman"]["fly"]["needs_native"] is False
    assert not {c for c, _ in codes(_findings(native), qa.ERROR)} & {"hand-posed-for-missing-prop", "prop-without-carrier"}


def test_the_expression_the_plan_asks_for_is_used_or_reported(tmp_path):
    library = _library_with(tmp_path, native_fly=True)
    assert library.pose("hanuman", "stand", "fierce").expression == "fierce"
    assert library.pose("hanuman", "stand", "fierce").eyes == "open"
    assert library.pose("hanuman", "stand", "grief").expression == "grief"
    assert library.pose("jambavan", "stand", "fierce").expression == "calm"                          # no art for that: the calm art, and the check says so
    assert library.pose("jambavan", "stand", "determined").expression == "calm"                      # the calm art is calm-and-determined

    def fierce_jambavan(data):
        data["scenes"][2]["cast"][0]["expression"] = "fierce"
    assert ("expression-missing", 3) in codes(_findings(library, plan_edit=fierce_jambavan), qa.WARN)
    assert not [f for f in _findings(library) if f.code == "expression-missing"]                      # the real plan's "determined" is covered


def test_a_named_character_must_be_on_screen(tmp_path):
    library = _library_with(tmp_path, native_fly=True)

    def drop_jambavan(data):
        data["scenes"][2]["cast"] = [m for m in data["scenes"][2]["cast"] if m["character_id"] != "jambavan"]
    assert ("named-not-shown", 3) in codes(_findings(library, plan_edit=drop_jambavan), qa.ERROR)    # "तब जाम्बवान ने कहा" but no Jambavan
    assert not [f for f in _findings(library) if f.code == "named-not-shown"]                         # the real plan shows everyone it names


def test_whole_word_names_only():
    class C:
        id, display_name = "rama", "श्रीराम"
    assert qa.named_characters("रामायण की कथा", [C()], {"rama"}) == set()
    assert qa.named_characters("तब राम ने कहा", [C()], {"rama"}) == {"rama"}
    assert qa.named_characters("राम और लक्ष्मण", [C()], {"rama", "lakshmana"}) == {"rama", "lakshmana"}


def test_eyes_props_and_waking_lines_are_checked(tmp_path):
    def close_eyes(m):
        m["characters"]["hanuman"]["stand"]["eyes"] = "closed"
    assert ("eyes-closed", 1) in codes(_findings(_library_with(tmp_path / "a", native_fly=True, edit=close_eyes)), qa.ERROR)

    def hold_a_mountain(m):
        m["characters"]["hanuman"]["stand"]["holds"] = "mountain"
    assert ("prop-without-carrier", 1) in codes(_findings(_library_with(tmp_path / "b", native_fly=True, edit=hold_a_mountain)), qa.ERROR)

    def lie_while_waking(data):
        for member in data["scenes"][6]["cast"]:
            member["pose"] = "lie"
    library = _library_with(tmp_path / "c", native_fly=True)
    assert ("lying-while-waking", 7) in codes(_findings(library, plan_edit=lie_while_waking), qa.ERROR)    # "वानर ऐसे जागे" but they lie down


def test_figures_stay_out_of_the_caption_band_and_scenes_do_not_repeat(tmp_path):
    library = _library_with(tmp_path, native_fly=True)
    base = _findings(library)
    assert not [f for f in base if f.code in {"caption-overlap", "empty-scene"}]                      # the lying figures now sit above the captions

    def sink(setups):
        setups[0].layers[0].bottom = 1100
    assert ("caption-overlap", 1) in codes(_findings(library, setup_edit=sink), qa.ERROR)

    def repeat(setups):
        clone = copy.copy(setups[0])
        clone.index = 1
        setups[1] = clone
    assert ("same-as-previous", 2) in codes(_findings(library, setup_edit=repeat), qa.WARN)


def test_the_real_plan_with_a_complete_library_has_no_errors(tmp_path):
    findings = _findings(_library_with(tmp_path, native_fly=True))
    assert not [f for f in findings if f.level == qa.ERROR], findings


@needs_ffmpeg
@pytest.mark.parametrize("source,expect", [
    ("testsrc2=size=270x480:rate=10:duration=6", set()),
    ("testsrc2=size=270x480:rate=10:duration=6,drawbox=x=0:y=0:w=30:h=480:color=black:t=fill", {"black-bars"}),
    ("color=c=black:size=270x480:rate=10:duration=6", {"black-frame"}),
    ("color=c=0x80a0c0:size=270x480:rate=10:duration=12", {"frozen-stretch"}),
])
def test_frame_checks_find_bars_black_frames_and_frozen_stretches(tmp_path, source, expect):
    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", source, "-pix_fmt", "yuv420p", str(video)], check=True)
    assert {f.code for f in qa.check_video(video)} == expect


@needs_ffmpeg
def test_a_failing_plan_stops_before_anything_is_rendered(tmp_path):
    library = _library_with(tmp_path, native_fly=False)                # the flight is cut from a carrying pose
    plan = _plan()
    timings = tuple(SceneTiming(i, i, i + 1, i, i + 1) for i in range(len(plan.scenes)))
    out = tmp_path / "x.mp4"
    renderer = CutoutRenderer(library.root)
    with pytest.raises(CutoutError, match="hand is still posed|hands are still posed"):
        renderer(RenderPlan(plan, timings, (), (), 8.0, 270, 480, 30), out)
    assert not out.exists()                                            # nothing was drawn
    report = json.loads((tmp_path / "cutout-report.json").read_text())
    assert any(f["code"] == "hand-posed-for-missing-prop" for f in report["qa"])


def test_a_custom_cast_spec_and_an_exact_place_background(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    _sheet(raw / "sheet-x.png")
    panels = Image.new("RGB", (4 * 300, 500))
    for i in range(4):
        ImageDraw.Draw(panels).rectangle((i * 300, 0, i * 300 + 299, 499), fill=(30 + 40 * i, 60, 120))
    panels.save(raw / "bg-x.png")
    cells = [["a", "stand", "front"], ["a", "point", "left"], ["a", "kneel", "left"], ["b", "stand", "front"], ["b", "point", "right"], ["b", "kneel", "left"]]
    manifest = library_build.build(raw, tmp_path / "lib", sheets={"sheet-x": cells}, backgrounds={"bg-x": ["palace-day", "palace-night", "fort-day", "hill-dawn"]})
    assert set(manifest["characters"]) == {"a", "b"} and "stand" in manifest["characters"]["a"]
    library = Library(tmp_path / "lib")
    assert library.background_key("palace", "night") == "palace-night"      # a palace has its own art here: not the fort family's
    assert library.background_key("courtyard", "day") == "fort-day"        # a place without its own art falls back to its family
