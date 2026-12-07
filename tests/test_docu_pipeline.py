"""The documentary pipeline with fakes: no model, no voice engine, no ffmpeg."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from tubeforge.docu import images, run, schema, script_prompt, storyboard, timeline

STYLE = {"name": "Painted", "prompt": "Hand-painted editorial illustration, muted palette, no text anywhere in the image"}


def scene(number: int, words: int = 25, images_: tuple[str, ...] = ("img_a",), claims: tuple[str, ...] = ("s1",)) -> dict:
    body = " ".join(["word"] * (words - 1)) + " end."
    return {"id": f"sc{number:02d}", "narration": body, "images": list(images_), "claim_ids": list(claims)}


def plan_data(scenes_per_chapter: int = 2, chapters: int = 2, words: int = 25) -> dict:
    count = 0
    chapter_list = []
    for c in range(chapters):
        rows = []
        for _ in range(scenes_per_chapter):
            count += 1
            rows.append(scene(count, words, ("img_a", "img_b") if count % 2 else ("img_a",)))
        chapter_list.append({"title": f"Chapter {c + 1}", "scenes": rows})
    return {"topic": "t", "title": "A test film", "hook_question": "Why?", "style": STYLE,
            "sources": [{"id": "s1", "title": "Source one", "url": "https://example.org"}],
            "images": [{"id": "img_a", "prompt": "A quiet harbour at dawn"}, {"id": "img_b", "kind": "map", "prompt": "A coastline seen from above"}],
            "chapters": chapter_list}


def make_plan(**kwargs) -> schema.DocuPlan:
    return schema.DocuPlan.model_validate(plan_data(**kwargs))


def test_plan_validates_and_estimates_length():
    plan = make_plan()
    assert len(plan.scenes) == 4 and plan.words == 100
    assert plan.estimated_seconds == pytest.approx(100 / 2.5 + 0.6 * 4)


def test_style_must_forbid_text():
    data = plan_data()
    data["style"] = {"name": "Painted", "prompt": "Hand-painted editorial illustration, muted palette"}
    with pytest.raises(ValueError, match="no text"):
        schema.DocuPlan.model_validate(data)


def test_unknown_image_source_and_unused_image_are_rejected():
    data = plan_data()
    data["chapters"][0]["scenes"][0]["images"] = ["zzz"]
    with pytest.raises(ValueError, match="unknown image"):
        schema.DocuPlan.model_validate(data)
    data = plan_data()
    data["chapters"][0]["scenes"][0]["claim_ids"] = ["nope"]
    with pytest.raises(ValueError, match="unknown source"):
        schema.DocuPlan.model_validate(data)
    data = plan_data()
    data["images"].append({"id": "extra", "prompt": "An image nothing uses at all"})
    with pytest.raises(ValueError, match="no scene uses"):
        schema.DocuPlan.model_validate(data)


def test_narration_needs_punctuation_and_a_sane_length():
    with pytest.raises(ValueError):
        schema.Scene(id="sc01", narration="no stop " * 20, images=["img_a"])
    with pytest.raises(ValueError):
        schema.Scene(id="sc01", narration="Too short.", images=["img_a"])


def test_length_problems_for_short_plan_and_long_shot():
    short = make_plan()
    assert any("under" in p for p in schema.length_problems(short))
    long = make_plan(scenes_per_chapter=12, chapters=6, words=55)     # ~72 scenes of 55 words
    problems = schema.length_problems(long)
    assert any("on screen" in p for p in problems)


def test_ten_minute_plan_passes():
    plan = make_plan(scenes_per_chapter=9, chapters=6, words=28)       # 54 scenes x 28 words
    assert plan.estimated_seconds >= 570
    assert not [p for p in schema.length_problems(plan) if "under" in p or "over" in p]


def test_timeline_tiles_the_film_and_uses_measured_durations():
    plan = make_plan()
    durations = {s.id: 10.0 for s in plan.scenes}
    tl = timeline.build(plan, durations)
    assert tl.shots[0].start == 0.0
    for current, following in zip(tl.shots, tl.shots[1:]):
        assert current.start + current.duration == pytest.approx(following.start, abs=0.002)
    last = tl.shots[-1]
    assert last.start + last.duration == pytest.approx(tl.duration, abs=0.002)
    assert tl.scene_starts["sc01"] == pytest.approx(timeline.LEAD_S)
    assert tl.shots[0].first_in_chapter and [s.first_in_chapter for s in tl.shots].count(True) == 2


def test_second_image_in_a_scene_flips_the_motion():
    plan = make_plan()
    tl = timeline.build(plan, {s.id: 10.0 for s in plan.scenes})
    two = [s for s in tl.shots if s.scene == "sc01"]
    assert len(two) == 2 and two[0].motion == "zoom_in" and two[1].motion == "zoom_out"


@pytest.mark.parametrize("motion", ["zoom_in", "zoom_out", "pan_left", "pan_right", "pan_up", "pan_down", "hold"])
def test_kenburns_filter_is_well_formed(motion):
    text = timeline.kenburns_filter(motion, 6.0)
    assert "zoompan" in text and "d=150" in text and "fade=t=in" in text and text.endswith("format=yuv420p")
    assert text.count("'") % 2 == 0


def test_caption_chunks_split_on_sentences_and_limits():
    words = [(w, i * 0.3, i * 0.3 + 0.25) for i, w in enumerate("One two three. Four five six seven eight nine ten eleven.".split())]
    chunks = timeline.chunk_words(words)
    assert chunks[0][0] == "One two three."
    assert all(len(text.split()) <= 7 for text, _, _ in chunks)
    doc = timeline.ass_document(chunks, [("Chapter 1", 0.6)])
    assert "Dialogue: 1,0:00:00.60" in doc and "Chapter 1" in doc and doc.count("Dialogue: 0") == len(chunks)


def test_storyboard_prefixes_style_and_forbids_text():
    plan = make_plan()
    reqs = storyboard.requests(plan)
    assert [r.id for r in reqs] == ["img_a", "img_b"]
    assert reqs[0].prompt.startswith(plan.style.prompt) and "no text" in reqs[0].prompt
    assert "img_a.png" in storyboard.checklist_markdown(plan)
    changed = plan.model_copy(update={"style": plan.style.model_copy(update={"prompt": plan.style.prompt + " Blue."})})
    assert storyboard.requests(changed)[0].digest != reqs[0].digest


def test_folder_provider_reports_missing_and_finds_files(tmp_path):
    reqs = storyboard.requests(make_plan())
    got, missing = images.collect(reqs, images.FolderProvider(), tmp_path)
    assert not got and set(missing) == {"img_a", "img_b"}
    (tmp_path / "img_a.png").write_bytes(b"x" * 2000)
    got, missing = images.collect(reqs, images.FolderProvider(), tmp_path)
    assert set(got) == {"img_a"} and set(missing) == {"img_b"}


def test_codex_provider_takes_the_tools_own_copy_and_stops_at_its_budget(tmp_path):
    store = tmp_path / "store"
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        session = f"0000aaaa-0000-0000-0000-{len(calls):012d}"
        (store / session).mkdir(parents=True)
        (store / session / "exec-1.png").write_bytes(b"p" * 5000)
        return type("Done", (), {"returncode": 0, "stdout": "", "stderr": f"header\nsession id: {session}\n"})()

    reqs = storyboard.requests(make_plan())
    provider = images.CodexImageProvider(max_images=1, run=fake_run, store=store)
    got, missing = images.collect(reqs, provider, tmp_path / "out")
    assert set(got) == {"img_a"} and "budget" in missing["img_b"] and len(calls) == 1
    assert got["img_a"].read_bytes() == b"p" * 5000 and not list((tmp_path / "out").glob(".codex-*"))
    again, _ = images.collect(reqs[:1], provider, tmp_path / "out")
    assert len(calls) == 1 and again["img_a"] == got["img_a"]                 # an existing file is never regenerated
    silent = images.CodexImageProvider(run=lambda *a, **k: type("D", (), {"returncode": 0, "stdout": "", "stderr": ""})(), store=store)
    _, missing = images.collect(reqs[1:], silent, tmp_path / "out")
    assert "no image" in missing["img_b"]


def test_collect_can_run_in_parallel(tmp_path):
    reqs = storyboard.requests(make_plan())
    got, missing = images.collect(reqs, images.PlaceholderProvider(), tmp_path, workers=2)
    assert set(got) == {"img_a", "img_b"} and not missing


def test_parse_plan_reports_json_schema_and_length_problems():
    assert script_prompt.parse_plan("nothing")[0] is None
    plan, problems = script_prompt.parse_plan("Here: " + json.dumps(plan_data()))
    assert plan is not None and any("under" in p for p in problems)
    plan, problems = script_prompt.parse_plan(json.dumps({"topic": "x"}))
    assert plan is None and problems
    assert "about 10 minutes" in script_prompt.build_prompt("Topic X")


def test_end_to_end_with_fakes(tmp_path):
    plan = make_plan(scenes_per_chapter=2, chapters=2)
    commands: list[list[str]] = []

    def runner(command: list[str]) -> None:
        commands.append(command)
        Path(command[-1]).write_bytes(b"v" * 4096)

    def tts(text, voice):
        return np.full(int(24000 * 0.1 * len(text.split())), 0.1, dtype=np.float32), 24000

    def master(raw: Path, final: Path) -> dict:
        final.write_bytes(raw.read_bytes())
        return {"fake": True}

    out = run.run(plan, tmp_path, provider=images.PlaceholderProvider(), tts=tts, resample=lambda x, a, b: np.repeat(x, b // a),
                  master=master, allow_short=True, allow_placeholders=True, runner=runner)
    assert out.final.exists() and out.report["placeholders"] == ["img_a", "img_b"] and out.report["alignment"] == "estimate"
    assert sum("shot_" in c[-1] for c in commands) == len(json.loads(out.timeline.read_text())["shots"])
    assert "Chapters" in out.description.read_text() and "AI-generated" in out.description.read_text()
    with pytest.raises(run.DocuError, match="placeholder"):
        run.run(plan, tmp_path / "second", provider=images.PlaceholderProvider(), tts=tts, resample=lambda x, a, b: x, master=master, allow_short=True, runner=runner)


def test_ffmpeg_commands_are_resumable_and_escape_subtitle_paths(tmp_path):
    from tubeforge.docu import render

    plan = make_plan()
    tl = timeline.build(plan, {s.id: 10.0 for s in plan.scenes})
    seen: list[list[str]] = []

    def runner(command):
        seen.append(command)
        Path(command[-1]).write_bytes(b"v" * 4096)

    imgs = {"img_a": tmp_path / "a.png", "img_b": tmp_path / "b.png"}
    first = render.render_shots(tl.shots, imgs, tmp_path / "shots", runner=runner)
    assert len(first) == len(tl.shots) == len(seen)
    again = render.render_shots(tl.shots, imgs, tmp_path / "shots", runner=runner)
    assert again == first and len(seen) == len(tl.shots)          # nothing re-rendered on restart
    command = render.final_command(tmp_path / "s.mp4", tmp_path / "m.wav", Path("/tmp/it's: odd/c.ass"), tmp_path / "f.mp4")
    assert "subtitles='/tmp/it\\'s\\: odd/c.ass'" in command[command.index("-vf") + 1]
    assert command[command.index("-s") + 1] == "1920x1080"


def test_qa_probe_contract_and_sheet_command(tmp_path):
    from tubeforge.docu import qa

    good = {"streams": [{"codec_type": "video", "width": 1920, "height": 1080, "codec_name": "h264", "r_frame_rate": "25/1"},
                        {"codec_type": "audio", "codec_name": "aac"}], "format": {"duration": "612.0"}}
    assert qa.probe_problems(good, lufs=-14.0, true_peak=-2.0) == []
    bad = {"streams": [{"codec_type": "video", "width": 1280, "height": 720, "codec_name": "hevc", "r_frame_rate": "30/1"}],
           "format": {"duration": "100"}}
    problems = qa.probe_problems(bad, lufs=-20.0, true_peak=0.0)
    assert len(problems) == 7
    assert qa.probe_problems({"streams": []}) == ["no video stream"]
    command = qa.contact_sheet_command(tmp_path / "f.mp4", tmp_path / "s.png", seconds=600)
    assert "tile=6x4" in command[command.index("-vf") + 1] and "fps=24/600.000" in command[command.index("-vf") + 1]


def test_draft_substitution_uses_the_nearest_existing_picture_and_says_so(tmp_path):
    plan = make_plan()
    new, chosen = run.substitute_missing(plan, {"img_a"})
    assert chosen == {"img_b": "img_a"}
    assert {ref for sc in new.scenes for ref in sc.images} == {"img_a"} and [i.id for i in new.images] == ["img_a"]
    with pytest.raises(run.DocuError):
        run.substitute_missing(plan, set())


def test_split_sheet_cuts_four_panels_without_the_gutter():
    from PIL import Image

    sheet = Image.new("RGB", (1672, 941), (10, 10, 10))
    colours = [(200, 30, 30), (30, 200, 30), (30, 30, 200), (200, 200, 30)]
    for index, colour in enumerate(colours):
        column, row = index % 2, index // 2
        sheet.paste(colour, (column * 836 + (3 if column else 0), row * 470 + (3 if row else 0), (column + 1) * 836 - (0 if column else 3), (row + 1) * 470 - (0 if row else 3)))
    panels = images.split_sheet(sheet)
    assert [p.size for p in panels] == [(1920, 1080)] * 4
    for panel, colour in zip(panels, colours):
        edge = panel.getpixel((2, 2)), panel.getpixel((1900, 1060))
        assert all(abs(a - b) < 25 for pixel in edge for a, b in zip(pixel, colour)), (edge, colour)   # no dark gutter at any corner


def test_sheet_provider_makes_one_call_per_four_pictures(tmp_path):
    from PIL import Image

    store = tmp_path / "store"
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command[-1])
        session = f"0000bbbb-0000-0000-0000-{len(calls):012d}"
        (store / session).mkdir(parents=True)
        Image.new("RGB", (1672, 941), (90, 60, 40)).save(store / session / "sheet.png")
        return type("Done", (), {"returncode": 0, "stdout": "", "stderr": f"session id: {session}\n"})()

    plan = make_plan()
    ids = [f"img_x{n}" for n in range(5)]
    reqs = [storyboard.ImageRequest(i, "scene", f"Scene number {n} painted in detail", "d" * 12, f"{i}.png") for n, i in enumerate(ids)]
    provider = images.SheetImageProvider(max_images=5, run=fake_run, store=store, workers=1)
    got, missing = images.collect(reqs, provider, tmp_path / "out")
    assert len(calls) == 2 and set(got) == set(ids) and not missing           # 5 pictures -> 2 sheets
    assert "Panel 4 (bottom-right)" in calls[0] and "Panel 4 (bottom-right): any extra scene" in calls[1]
    again, _ = images.collect(reqs, provider, tmp_path / "out")
    assert len(calls) == 2                                                     # nothing is regenerated
    tight = images.SheetImageProvider(max_images=1, run=fake_run, store=store, workers=1)
    got, missing = images.collect(reqs, tight, tmp_path / "other")
    assert len(got) == 4 and len(missing) == 1 and plan


def test_reel_mode_is_portrait_captionless_and_copies_the_video(tmp_path):
    from tubeforge.docu import render

    plan = make_plan(scenes_per_chapter=2, chapters=1)
    assert "9:16" in storyboard.requests(plan, "portrait")[0].prompt and "16:9" in storyboard.requests(plan)[0].prompt
    command = render.final_command(tmp_path / "s.mp4", tmp_path / "m.wav", None, tmp_path / "f.mp4")
    assert command[command.index("-c:v") + 1] == "copy" and "-vf" not in command
    commands: list[list[str]] = []

    def runner(cmd):
        commands.append(cmd)
        Path(cmd[-1]).write_bytes(b"v" * 4096)

    def tts(text, voice):
        return np.full(int(24000 * 0.1 * len(text.split())), 0.1, dtype=np.float32), 24000

    out = run.run(plan, tmp_path, provider=images.PlaceholderProvider(), tts=tts, resample=lambda x, a, b: np.repeat(x, b // a),
                  master=lambda raw, final: (final.write_bytes(raw.read_bytes()), {})[1], allow_placeholders=True, runner=runner,
                  size=(1080, 1920), captions=False, minimum=10, maximum=300)
    assert out.report["alignment"].startswith("none") and not (tmp_path / "captions.ass").exists()
    assert any("1080" in c[c.index("-vf") + 1] and "1920" in c[c.index("-vf") + 1] for c in commands if "-vf" in c)
    assert "Narration is an AI voice" in out.description.read_text()


def test_a_supplied_music_track_becomes_a_bed_of_the_exact_length(tmp_path, monkeypatch):
    import importlib.util

    import soundfile as sf

    spec = importlib.util.spec_from_file_location("docu_make", Path(__file__).resolve().parents[1] / "scripts" / "docu_make.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    track = tmp_path / "bed.wav"
    def decode(command, **kwargs):
        assert command[command.index("-i") + 1] == str(track)
        assert command[command.index("-ar") + 1] == "48000"
        samples = 0.125 * np.sin(np.arange(48_000 * 6) * (2 * np.pi * 220 / 48_000))
        sf.write(command[-1], np.repeat(samples[:, None], 2, axis=1), 48_000)

    monkeypatch.setattr(module.subprocess, "run", decode)
    samples = 48_000 * 17                                   # longer than the track: it must loop
    bed = module.load_music(track, samples, 48_000)
    assert bed.shape == (2, samples)
    assert abs(float(bed[:, 0].max())) < 0.05 and abs(float(bed[:, -1].max())) < 0.05          # faded in and out
    assert float(abs(bed[:, samples // 2:samples // 2 + 480]).max()) > 0.05                                         # but present in the middle
