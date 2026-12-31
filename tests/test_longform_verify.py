"""The long-form correctness gate: it must reject each kind of mistake that reached a finished video."""
from __future__ import annotations

from pathlib import Path

from tubeforge.pipeline import longform_tech as lf
from tubeforge.pipeline import longform_verify as verify

SCRIPT = """## c01 | A shortener in four minutes
@term {"title":"python","lines":[{"cmd":"def double(n):"},{"out":"    return n + n"}]}
Here it is. Even with two callers, only one of them wins.
"""


def _video(tmp_path: Path, script: str = SCRIPT, proofs: str | None = None):
    (tmp_path / "script.lf").write_text(script, encoding="utf-8")
    beats = lf.parse_script(tmp_path / "script.lf")
    if proofs is not None:
        (tmp_path / "proofs.py").write_text(proofs.replace("HASH", verify.scene_hash(beats[0])), encoding="utf-8")
    return beats


def test_code_without_a_proof_is_rejected(tmp_path):
    assert "no proof" in verify.check_content(_video(tmp_path), tmp_path)[0]


def test_proof_must_run_the_code_on_screen_and_must_pass(tmp_path):
    lazy = '@proof("HASH")\ndef p(s):\n    assert True\n'
    assert "never ran" in verify.check_content(_video(tmp_path, proofs=lazy), tmp_path)[0]
    wrong = '@proof("HASH")\ndef p(s):\n    assert s.run()["double"](2) == 5, "wrong answer"\n'
    assert "PROOF FAILED" in verify.check_content(_video(tmp_path, proofs=wrong), tmp_path)[0]
    good = '@proof("HASH")\ndef p(s):\n    assert s.run()["double"](2) == 4\n'
    assert verify.check_content(_video(tmp_path, proofs=good), tmp_path) == []


def test_an_edit_makes_the_proof_stale(tmp_path):
    good = '@proof("HASH")\ndef p(s):\n    s.run()\n'
    _video(tmp_path, proofs=good)
    for edited in (SCRIPT.replace("n + n", "n * n"), SCRIPT.replace("only one", "only one single")):
        assert "no proof" in verify.check_content(_video(tmp_path, edited), tmp_path)[0]


def test_table_columns_and_chat_speakers(tmp_path):
    script = '## c1 | t\n@table {"head":["a","b"],"rows":[["1"]]}\nWords.\n\n@chat {"msgs":[{"who":"boss","t":"hi"}]}\nWords.\n'
    problems = " ".join(verify.check_content(_video(tmp_path, script), tmp_path))
    assert "column counts" in problems and "unknown chat speaker" in problems


def test_placeholders_and_promised_links(tmp_path):
    beats = _video(tmp_path, "## c1 | t\n@title {}\nThe notes are in the description. Bye.\n")
    assert len(verify.check_publish(beats, {}, "Notes: GITHUB_NOTES_LINK_TO_ADD")) == 2
    spec = {"youtube": {"links": [{"promise": "notes", "url": "https://github.com/x/y"}]}}
    assert verify.check_publish(beats, spec, "Notes: https://github.com/x/y") == []
    assert "missing" in verify.check_publish(beats, spec, "no link here")[0]


def test_a_promised_duration_must_match_the_chapter(tmp_path):
    beats = _video(tmp_path)
    timeline = {"total": 72.0, "chapters": [{"title": "A shortener in four minutes", "t": 0.0}]}
    assert "lasts 1.2 minutes" in verify.check_timed(beats, timeline)[0]
    assert verify.check_timed(beats, {**timeline, "total": 230.0}) == []


def test_a_chart_bar_cued_too_late_to_finish_counting_is_blocked(tmp_path):
    beats = _video(tmp_path)
    scene = {"kind": "lanes", "a": 10.0, "b": 20.0, "p": {"entries": [{"name": "early", "_t": 2.0}, {"name": "late", "_t": 8.5}]}}
    problems = verify.check_timed(beats, {"total": 20.0, "chapters": [{"title": "x", "t": 0.0}], "scenes": [scene]})
    assert len(problems) == 1 and "'late'" in problems[0]


def test_an_old_segment_is_never_reused_after_a_change(tmp_path, monkeypatch):
    from tubeforge.rendering.tech import frames
    made = []

    def fake_render(page, timeline, out, **kwargs):
        made.append(out.name)
        out.write_bytes(b"x")
    monkeypatch.setattr(frames, "render_frames", fake_render)
    monkeypatch.setattr(frames.subprocess, "run", lambda cmd, **kw: Path(cmd[-1]).write_bytes(b"x"))
    page = tmp_path / "kit.html"
    page.write_text("one")
    for _ in range(2):
        frames.render_frames_resumable(page, {"total": 10.0}, tmp_path / "video.mp4")
    assert len(made) == 1, "unchanged inputs resume"
    page.write_text("two")
    frames.render_frames_resumable(page, {"total": 10.0}, tmp_path / "video.mp4")
    assert len(made) == 2, "a changed page must be drawn again"


def test_gate_requires_proofs_for_new_projects_and_recognizes_legacy(tmp_path, monkeypatch):
    import importlib.util

    script = Path(__file__).resolve().parents[1] / "scripts/longform_tech/make.py"
    spec = importlib.util.spec_from_file_location("longform_make", script)
    make = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(make)
    monkeypatch.setattr(make, "ROOT", tmp_path)
    legacy = tmp_path / "config/longform-tech/dsa-day01"
    legacy.mkdir(parents=True)
    assert not make.requires_proofs(legacy)
    (legacy / "proofs.py").write_text("# proofs are incomplete")
    assert make.requires_proofs(legacy)
    assert make.requires_proofs(tmp_path / "new-project")
    assert make.requires_proofs(tmp_path / "other/dsa-day01")
    assert make.requires_proofs(tmp_path / "config/longform-tech/system-design")


def test_changed_render_inputs_preserve_previous_segments(tmp_path, monkeypatch):
    from tubeforge.rendering.tech import frames

    monkeypatch.setattr(frames, "render_frames", lambda page, timeline, out, **kw: out.write_bytes(b"segment"))
    monkeypatch.setattr(frames.subprocess, "run", lambda cmd, **kw: Path(cmd[-1]).write_bytes(b"joined"))
    page = tmp_path / "kit.html"
    page.write_text("first")
    frames.render_frames_resumable(page, {"total": 10.0}, tmp_path / "video.mp4")
    old_segment = next((tmp_path / "segments").glob("*/seg_000.mp4"))
    page.write_text("second")
    frames.render_frames_resumable(page, {"total": 10.0}, tmp_path / "video.mp4")
    assert old_segment.read_bytes() == b"segment"
    assert len(list((tmp_path / "segments").glob("*/seg_000.mp4"))) == 2
    logos = tmp_path / "logos"
    logos.mkdir()
    (logos / "brand.svg").write_text("brand")
    frames.render_frames_resumable(page, {"total": 10.0}, tmp_path / "video.mp4")
    assert len(list((tmp_path / "segments").glob("*/seg_000.mp4"))) == 3
