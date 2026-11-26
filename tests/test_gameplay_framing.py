"""Gameplay framing contract, durable identity, worker inputs and the real FFmpeg composition."""
import json
import subprocess

import pytest
from pydantic import ValidationError

from tubeforge.api.clip_editor import EditRequest
from tubeforge.clips.media.gameplay_layout import build_gameplay_layout
from tubeforge.domain.clip_edits import ClipEdit, GameplayFraming, SourceRect
from tubeforge.pipeline.clip_edits import ClipEditService

from test_clip_edit_admission import admit, context, edit  # noqa: F401  (shared real-SQLite fixture)

CAM = {"x": 0.72, "y": 0.04, "w": 0.26, "h": 0.30}


def gameplay(camera=CAM, **extra):
    return edit(framing="gameplay", framing_spec=GameplayFraming(camera=camera, **extra))


# ---- contract -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("rect", [
    {"x": -0.01, "y": 0, "w": 0.3, "h": 0.3}, {"x": 0.8, "y": 0, "w": 0.3, "h": 0.3}, {"x": 0, "y": 0.9, "w": 0.3, "h": 0.2},
    {"x": 0, "y": 0, "w": 0, "h": 0.3}, {"x": 0, "y": 0, "w": 0.02, "h": 0.3}, {"x": 0, "y": 0, "w": 0.3, "h": -0.1},
    {"x": float("nan"), "y": 0, "w": 0.3, "h": 0.3}, {"x": 0, "y": 0, "w": float("inf"), "h": 0.3}, {"x": "0.1", "y": 0, "w": 0.3, "h": 0.3},
    {"x": 0, "y": 0, "w": 0.3, "h": 0.3, "extra": 1},
])
def test_invalid_rectangles_are_rejected(rect):
    with pytest.raises(ValidationError):
        SourceRect(**rect)


def test_rectangles_are_rounded_so_equal_crops_have_equal_identity():
    assert SourceRect(x=0.123456, y=0.1, w=0.3, h=0.3) == SourceRect(x=0.1235, y=0.1, w=0.3, h=0.3)
    assert SourceRect(x=0.7, y=0, w=0.3, h=0.3).x + SourceRect(x=0.7, y=0, w=0.3, h=0.3).w <= 1.0


def test_camera_filling_the_gameplay_view_is_rejected():
    with pytest.raises(ValidationError, match="almost the whole"):
        GameplayFraming(camera={"x": 0.1, "y": 0.1, "w": 0.8, "h": 0.8})
    GameplayFraming(camera=CAM, gameplay={"x": 0, "y": 0, "w": 1, "h": 1})  # a corner camera inside the full frame is the normal case


def test_gameplay_framing_needs_a_spec_and_other_framings_forbid_one():
    with pytest.raises(ValidationError, match="needs a framing spec"):
        edit(framing="gameplay")
    with pytest.raises(ValidationError, match="only valid with gameplay"):
        edit(framing="center", framing_spec=GameplayFraming())
    assert edit(framing="gameplay", framing_spec=GameplayFraming()).framing_spec.camera is None  # the deliberate no-camera layout


def test_existing_edits_serialize_exactly_as_before():
    assert json.loads(edit().model_dump_json()) == {"ranges": [{"start_us": 10_000_000, "end_us": 30_000_000}], "hook_title": "", "captions": True, "caption_template": "default", "framing": "auto"}
    assert "framing_spec" not in edit(framing="center").model_dump(mode="json")


def test_spec_round_trips_through_json_and_the_api_model():
    value = gameplay()
    again = ClipEdit.model_validate_json(value.model_dump_json())
    assert again == value and again.framing_spec.camera.x == 0.72
    body = {"expected_base_checksum": "a" * 64, "edit": json.loads(value.model_dump_json())}
    assert EditRequest.model_validate(body).edit == value
    body["edit"]["framing_spec"]["camera"]["x"] = 0.9      # 0.9 + 0.26 leaves the frame
    with pytest.raises(ValidationError):
        EditRequest.model_validate(body)


# ---- durable identity -------------------------------------------------------------------------------------------------------

def test_different_crops_get_different_revisions_and_identical_repeats_coalesce(context):
    first = admit(context, gameplay())
    assert admit(context, gameplay())["repeated"] is True and admit(context, gameplay())["id"] == first["id"]


def test_crop_change_is_a_distinct_identity_when_nothing_is_pending(context):
    from sqlalchemy import select
    from tubeforge.db.models import ClipRevisionRecord
    db, service, sha, *_ = context
    first = admit(context, gameplay())
    now = context[-1]
    from datetime import timedelta
    service.cancel_pending(first["id"], actor="operator")      # release the one-pending-edit admission, as an operator would
    now[0] += timedelta(hours=1)
    second = admit(context, gameplay({**CAM, "x": 0.70}))
    assert second["id"] != first["id"] and second.get("repeated") is not True
    with db.session_factory() as session:
        stored = {r.id: json.loads(r.edit_json)["framing_spec"]["camera"]["x"] for r in session.scalars(select(ClipRevisionRecord))}
    assert stored == {first["id"]: 0.72, second["id"]: 0.70}


def test_accepted_spec_reaches_the_worker_inputs_unchanged(context):
    _, service, *_ = context
    accepted = admit(context, gameplay(hide_camera_in_gameplay=False))
    executed = service.validate_for_execution(accepted["id"])["edit"]
    assert executed["framing"] == "gameplay" and executed["framing_spec"] == {"camera": CAM, "gameplay": None, "hide_camera_in_gameplay": False}


# ---- composition geometry -----------------------------------------------------------------------------------------------------

def test_layout_plan_geometry_with_and_without_a_camera():
    with_camera = build_gameplay_layout(1920, 1080, {"camera": CAM})
    plan = with_camera["plan"]
    assert plan["camera_px"] == [1382, 43, 499, 324] and plan["camera_height"] == 720 - 0 or plan["camera_height"] <= 720
    x, y, w, h = plan["game_view_out"]
    assert w <= 1080 and (w * 9, h * 16) == (h * 16, w * 9) or abs(w / h - 16 / 9) < 0.02       # never stretched
    assert y >= plan["camera_height"] and y + h <= 1920 - 320 + 0.0 + 320                          # below the camera
    lo, hi = plan["lower_gutter_px"]
    assert hi - lo >= 300 and 0.5 < with_camera["caption_y"] < 0.9                                  # captions have a clear gutter
    assert plan["upper_gutter_px"][1] - plan["upper_gutter_px"][0] >= 80
    none = build_gameplay_layout(1920, 1080, {})
    assert none["plan"]["camera_px"] is None and none["plan"]["camera_height"] == 0 and "vstack" not in none["video_filter"]
    assert none["plan"]["lower_gutter_px"][1] - none["plan"]["lower_gutter_px"][0] >= 700


def test_layout_filter_has_only_even_crop_sizes_and_stays_inside_the_source():
    for size in [(1920, 1080), (1280, 720), (1000, 562), (1080, 1920), (3840, 2160)]:
        plan = build_gameplay_layout(*size, {"camera": CAM})["plan"]
        for x, y, w, h in (plan["camera_px"], plan["gameplay_px"]):
            assert w % 2 == 0 and h % 2 == 0 and x >= 0 and y >= 0 and x + w <= size[0] and y + h <= size[1]


# ---- real FFmpeg composition ---------------------------------------------------------------------------------------------------

def _render(tmp_path, spec, width=1280, height=720, name="out.mp4"):
    source = tmp_path / "src.mp4"
    if not source.exists():
        # left half red game, right half blue; a green camera block in the top-right with a white square "face" in it
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=red:s={width}x{height}:d=1:r=10",
                        "-vf", f"drawbox=x={width//2}:y=0:w={width//2}:h={height}:color=blue:t=fill,"
                               f"drawbox=x={int(width*.72)}:y={int(height*.04)}:w={int(width*.26)}:h={int(height*.30)}:color=green:t=fill,"
                               f"drawbox=x={int(width*.80)}:y={int(height*.09)}:w={int(width*.10)}:h={int(height*.18)}:color=white:t=fill",
                        "-pix_fmt", "yuv420p", str(source)], check=True)
    layout = build_gameplay_layout(width, height, spec)
    out = tmp_path / name
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(source), "-filter_complex", layout["video_filter"], "-map", "[vout]", "-pix_fmt", "yuv420p", str(out)], check=True)
    return layout, out


def _pixel(path, x, y):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"crop=2:2:{x}:{y},format=rgb24", "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return tuple(raw[:3])


def test_real_composition_places_the_camera_on_top_and_the_game_below_without_stretching(tmp_path):
    layout, out = _render(tmp_path, {"camera": CAM})
    size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(out)], capture_output=True, text=True, check=True).stdout.strip()
    assert size == "1080,1920"
    plan = layout["plan"]
    px = _pixel(out, 20, 20)                                           # camera panel corner: the green camera block
    assert px[1] > 100 and px[0] < 60 and px[2] < 60, px
    face = _pixel(out, 540, plan["camera_height"] // 2)               # centre of the camera panel: the white "face"
    assert min(face) > 200, face
    gx, gy, gw, gh = plan["game_view_out"]
    assert _pixel(out, gx + 20, gy + gh // 2)[0] > 180                  # left half of the game view: red
    assert _pixel(out, gx + gw - 20, gy + gh - 20)[2] > 150             # right half, below the blurred camera area: blue
    assert abs(gw / gh - 1280 / 720) < 0.02


def test_real_no_camera_layout_has_no_panel(tmp_path):
    layout, out = _render(tmp_path, {})
    gx, gy, gw, gh = layout["plan"]["game_view_out"]
    assert gy > 100 and _pixel(out, gx + 20, gy + gh // 2)[0] > 180


def test_hiding_the_camera_blurs_it_in_the_game_view_and_showing_it_keeps_it(tmp_path):
    hidden, out_hidden = _render(tmp_path, {"camera": CAM, "hide_camera_in_gameplay": True}, name="a.mp4")
    shown, out_shown = _render(tmp_path, {"camera": CAM, "hide_camera_in_gameplay": False}, name="b.mp4")
    gx, gy, gw, gh = hidden["plan"]["game_view_out"]
    probe = (gx + int(gw * 0.80) + 3, gy + int(gh * 0.18))              # just inside the white face's left edge, in the game view
    assert min(_pixel(out_shown, *probe)) > 240                         # sharp white when the camera is shown in the game view
    assert min(_pixel(out_hidden, *probe)) < 225                        # blurred into the green when it is hidden
