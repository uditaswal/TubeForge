from __future__ import annotations

import json
import re
import shlex
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from test_docu_pipeline import plan_data
from tubeforge.docu import fx, images, overlays, render, run, schema, timeline


def _plan(cards=(), effect_ids=(), **options):
    payload = plan_data(scenes_per_chapter=1, chapters=1)
    payload.update(options)
    payload["chapters"][0]["scenes"][0].update(overlays=list(cards), fx=list(effect_ids))
    return schema.DocuPlan.model_validate(payload)


def _manifest(folder):
    path = folder / "embers.mp4"
    path.touch()
    (folder / "manifest.json").write_text(json.dumps({
        "embers": {"file": path.name, "mode": "screen", "opacity": 0.55, "credit": "Embers by Artist"},
    }))
    return path


def _event(line):
    fields = line.split(",", 9)
    times = []
    for timestamp in fields[1:3]:
        hours, minutes, seconds = timestamp.split(":")
        times.append(int(hours) * 3600 + int(minutes) * 60 + float(seconds))
    return *times, fields[9]


def test_legacy_json_ass_kenburns_and_shot_command_match_baseline():
    old_json = json.dumps(plan_data(scenes_per_chapter=1, chapters=1))
    plan = schema.DocuPlan.model_validate_json(old_json)
    assert (plan.scenes[0].overlays, plan.scenes[0].fx, plan.zoom, plan.fx_notes) == ([], [], None, "")
    layout = timeline.build(plan, {"sc01": 6.0})
    golden = json.loads((Path(__file__).parent / "fixtures" / "docu_legacy_render.json").read_text())
    assert timeline.ass_document([("At the harbour.", 0.6, 2.0)], run.chapter_stamps(plan, layout)) == golden["ass"]
    assert {motion: timeline.kenburns_filter(motion, 6.0) for motion in golden["filters"]} == golden["filters"]
    assert render.shot_command(Path("harbour.png"), layout.shots[0], Path("shot.mp4")) == golden["command"]


def test_new_fields_survive_json_round_trip_and_zoom_tiles_the_whole_scene():
    plan = _plan([{"kind": "place", "lines": ["कुरुक्षेत्र", "हरियाणा"]}], ["embers"],
                 zoom=timeline.SAFE_ZOOM, fx_notes="Subtle warm glow.")
    assert schema.DocuPlan.model_validate_json(plan.model_dump_json()) == plan
    assert (plan.scenes[0].overlays[0].at, plan.scenes[0].overlays[0].hold) == (0.12, 2.5)
    shots = timeline.build(plan, {"sc01": 8.0}).shots
    assert all(shot.zoom == 0.07 for shot in shots)
    assert "1+0.07*" in timeline.kenburns_filter("zoom_in", 3, zoom=shots[0].zoom)
    assert "z='1.07'" in timeline.kenburns_filter("pan_right", 3, zoom=shots[0].zoom)
    assert timeline.kenburns_filter("hold", 3, zoom=0.07) == timeline.kenburns_filter("hold", 3)
    assert all(shot.zoom == 0 for shot in timeline.build(_plan(zoom=0), {"sc01": 8.0}).shots)


def test_new_schema_bounds():
    for kind, lines, at, hold in [
        ("unknown", ["Text"], 0, 2.5), ("place", [], 0, 2.5), ("place", [" "], 0, 2.5),
        ("place", ["x" * 91], 0, 2.5), ("place", ["x"] * 9, 0, 2.5),
        ("place", ["x"], 0.91, 2.5), ("place", ["x"], 0, -1),
    ]:
        with pytest.raises(ValueError):
            schema.Overlay(kind=kind, lines=lines, at=at, hold=hold)
    for effect_id in ("a", "Embers", "embers\n", "a" * 32):
        with pytest.raises(ValueError, match="fx ids"):
            _plan(effect_ids=[effect_id])
    with pytest.raises(ValueError):
        _plan(zoom=0.21)


@pytest.mark.parametrize("size", [(1920, 1080), (1080, 1920)])
def test_overlay_types_are_staggered_and_inside_safe_area(size):
    cards = [
        {"kind": "place", "lines": ["कुरुक्षेत्र {हरियाणा}", "PLAIN"]},
        {"kind": "calc", "lines": ["MULTIPLY", "SUBTRACT", "RESULT", "W" * 90], "at": 0.14},
        {"kind": "list", "lines": ["ITEMS", "FIRST", "SECOND"], "at": 0.52},
        {"kind": "stat", "lines": ["108", "VERSES"], "at": 0.78},
    ]
    plan = _plan(cards)
    seconds = {"sc01": 45.0}
    layout = timeline.build(plan, seconds)
    lines, styles = overlays.build(plan, layout, seconds, width=size[0], height=size[1])
    assert len(styles) == 4
    events = [_event(line) for line in lines]
    assert events == sorted(events, key=lambda event: event[0])
    for start, end, text in events:
        assert layout.scene_starts["sc01"] <= start < end <= layout.scene_starts["sc01"] + seconds["sc01"]
        for pos in re.findall(r"\\(?:move|pos)\(([^)]+)\)", text):
            values = list(map(int, pos.split(",")))
            points = zip(values[:4:2], values[1:4:2])
            assert all(90 <= x <= size[0] - 90 and 90 <= y <= size[1] - 90 for x, y in points)
    place, calc, listing, stat = [
        next(event for event in events if event[2].endswith(text))
        for text in ("PLAIN", "MULTIPLY", "ITEMS", "108")
    ]
    assert place[:2] == (6.0, 11.5)
    assert place[1] <= calc[0] < calc[1] <= listing[0] < listing[1] <= stat[0]
    first, result = (next(event for event in events if event[2].endswith(text)) for text in ("MULTIPLY", "W" * 90))
    assert first[0] < result[0] <= 0.6 + 45 * 0.75
    assert result[1] - result[0] == pytest.approx(2.5)
    size_tag = int(re.search(r"\\fs(\d+)", result[2])[1])
    assert size_tag * 90 * 0.9 * 1.12 <= min(1500, size[0] - 2 * 90)
    assert r"\fscx112\fscy112" in result[2]
    ass = timeline.ass_document([], [], overlay_lines=lines, overlay_styles=styles)
    assert r"कुरुक्षेत्र \{हरियाणा\}" in ass and "WrapStyle: 2" in ass
    assert r"\clip" in ass and r"\p1" in ass and r"\move" in ass


def test_overlay_windows_clamp_to_measured_voice_even_at_the_end_of_a_short_scene():
    plan = _plan([{"kind": "calc", "lines": ["A", "B"], "at": 0.9},
                  {"kind": "stat", "lines": ["1"], "at": 0.9}])
    seconds = {"sc01": 1.237}
    lines, _ = overlays.build(plan, timeline.build(plan, seconds), seconds)
    panel, number = _event(lines[0]), _event(lines[-1])
    assert 0.6 <= panel[0] < panel[1] <= number[0] < number[1] <= 1.837


def test_effect_inputs_and_graph_stack_in_plan_order(tmp_path):
    main = _manifest(tmp_path)
    manifest = fx.load_manifest(tmp_path)
    assert manifest["embers"].path == main
    effects = [manifest["embers"], replace(manifest["embers"], mode="overlay"), replace(manifest["embers"], mode="normal", opacity=0.2)]
    shot = timeline.Shot(0, "sc01", 0, "img_a", 0, 2, "pan_right", zoom=0.07)
    command = render.shot_command(Path("still.png"), shot, Path("shot.mp4"), effects=effects)
    assert command.count("-stream_loop") == 3 and command.count(str(main)) == 3
    assert "-vf" not in command and command[command.index("-map") + 1] == "[outv]"
    graph = command[command.index("-filter_complex") + 1]
    assert "z='1.07'" in graph and graph.count("trim=end_frame=50") == 3
    assert "[base][fx1]blend=all_mode=screen:all_opacity=0.55" in graph
    assert "[mixed1][fx2]blend=all_mode=overlay:all_opacity=0.55" in graph
    assert "[fx3][mixed2]blend=all_mode=normal:all_opacity=0.2" in graph


def test_bad_fx_fails_before_image_or_voice_work(tmp_path):
    _manifest(tmp_path)
    plan = _plan(effect_ids=["missing"])

    def fail(*args, **kwargs):
        pytest.fail("FX should fail before rendering or voice work")

    for folder, message in [(None, "--fx-dir"), (tmp_path, "unknown FX id 'missing'; manifest ids: embers")]:
        with pytest.raises(run.DocuError, match=message):
            run.run(plan, tmp_path / "out", provider=None, tts=fail, resample=fail, master=fail,
                    fx_dir=folder, runner=fail)
    assert not (tmp_path / "out").exists()


def test_cli_checks_fx_before_constructing_a_paid_voice(tmp_path, monkeypatch):
    from scripts import docu_make

    plan_file = tmp_path / "plan.json"
    plan_file.write_text(_plan(effect_ids=["embers"]).model_dump_json())
    monkeypatch.setattr("sys.argv", ["docu_make.py", "render", "--plan", str(plan_file), "--out",
                                    str(tmp_path / "out"), "--tts", "google"])
    monkeypatch.setattr(docu_make, "google_voice", lambda *args: pytest.fail("paid voice was constructed"))
    with pytest.raises(SystemExit, match="--fx-dir"):
        docu_make.main()


def test_pipeline_burns_overlays_without_captions_and_credits_used_fx(tmp_path):
    _manifest(tmp_path)
    plan = _plan([{"kind": "stat", "lines": ["108", "Verses"]}], ["embers", "embers"])
    commands = []
    fonts_dir = tmp_path / "fonts"

    def runner(command):
        commands.append(command)
        Path(command[-1]).write_bytes(b"v" * 4096)

    def master(raw, final):
        final.write_bytes(raw.read_bytes())
        return {}

    out = run.run(plan, tmp_path / "out", provider=images.PlaceholderProvider(),
                  tts=lambda text, voice: (np.ones(96_000, dtype=np.float32), 48_000),
                  resample=lambda samples, a, b: samples, master=master,
                  captions=False, fx_dir=tmp_path, fonts_dir=fonts_dir, runner=runner,
                  allow_short=True, allow_placeholders=True)
    ass = (out.directory / "captions.ass").read_text()
    assert "Dialogue: 3," in ass and "108" in ass and "Chapter 1" not in ass
    assert "Dialogue: 0," not in ass
    assert out.report["alignment"] == "none (no captions)"
    assert f"fontsdir='{fonts_dir}'" in commands[-1][commands[-1].index("-vf") + 1]
    assert out.description.read_text().count("Visual effects: Embers by Artist") == 1
    assert all(cmd.count("-stream_loop") == 2 for cmd in commands if "-filter_complex" in cmd)


def test_shot_resume_distinguishes_zoom_and_fx_changes(tmp_path):
    effect = fx.Effect(_manifest(tmp_path), "screen", 0.55, "Credit")
    shot = timeline.Shot(0, "sc01", 0, "img_a", 0, 2, "pan_right")
    commands = []

    def runner(command):
        commands.append(command)
        Path(command[-1]).write_bytes(b"v" * 4096)

    def render_once(shot, effects=()):
        return render.render_shots((shot,), {"img_a": tmp_path / "still.png"}, tmp_path / "shots",
                                   runner=runner, effects_by_scene={"sc01": effects})

    standard = render_once(shot)
    safe = render_once(replace(shot, zoom=0.07))
    with_fx = render_once(shot, (effect,))
    assert render_once(shot, (effect,)) == with_fx
    changed_fx = render_once(shot, (replace(effect, opacity=0.4),))
    assert len({standard[0], safe[0], with_fx[0], changed_fx[0]}) == len(commands) == 4


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg is unavailable")
def test_ffmpeg_two_second_overlay_fx_smoke(tmp_path):
    import soundfile as sf
    from PIL import Image

    size = (640, 360)
    Image.new("RGB", size, (36, 46, 64)).save(tmp_path / "still.png")
    sf.write(tmp_path / "silence.wav", np.zeros(96_000), 48_000)
    (tmp_path / "fonts").mkdir()

    def invoke(command):
        print(shlex.join(command), flush=True)
        result = subprocess.run(command, cwd=tmp_path, capture_output=True, text=True, timeout=30)
        assert result.returncode == 0, result.stderr

    invoke(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=0x702000:s=64x36:r=25:d=0.4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "embers.mp4"])
    shot = timeline.Shot(0, "sc01", 0, "img_a", 0, 2, "hold", zoom=0.07)
    effect = fx.Effect(Path("embers.mp4"), "screen", 0.55, "Fixture")
    invoke(render.shot_command(Path("still.png"), shot, Path("shot.mp4"), size=size, effects=(effect,)))
    plan = _plan([{"kind": "place", "lines": ["Kurukshetra {Haryana}", "Sacred landscape"], "at": 0.05}])
    seconds = {"sc01": 2.0}
    lines, styles = overlays.build(plan, timeline.Timeline((shot,), {"sc01": 0.0}, 2.0), seconds)
    (tmp_path / "overlays.ass").write_text(timeline.ass_document([], [], overlay_lines=lines, overlay_styles=styles), encoding="utf-8")
    invoke(render.final_command(Path("shot.mp4"), Path("silence.wav"), Path("overlays.ass"), Path("final.mp4"),
                                fonts_dir=Path("fonts"), size=size))
    invoke(["ffmpeg", "-y", "-v", "error", "-i", "final.mp4", "-vf", "fps=6,tile=6x2",
            "-frames:v", "1", "-threads", "1", "contact.png"])
    frame = Image.open(tmp_path / "contact.png").convert("RGB")
    assert frame.size == (3840, 720)
    midpoint = frame.crop((0, 360, 640, 720))
    # The backdrop warmed, and the lower-left region contains cream lettering and gold rule pixels.
    r, g, b = midpoint.getpixel((320, 50))
    assert r > 65 and 40 < g < 75 and 45 < b < 80
    region = np.array(midpoint.crop((30, 225, 380, 325)))
    r, g, b = region.transpose(2, 0, 1)
    assert np.count_nonzero((r > 190) & (g > 155) & (b > 100)) > 50
