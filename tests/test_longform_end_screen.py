import importlib.util
import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tubeforge.pipeline import longform_tech as lf
from tubeforge.rendering.tech import frames

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("add_end_screen", ROOT / "scripts/longform_tech/add_end_screen.py")
retrofit = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(retrofit)


def test_the_default_end_screen_is_five_seconds():
    assert lf.DEFAULT_END_SCREEN_SECONDS == 5.0
    assert lf.end_screen_seconds({"end_screen": True}) == 5.0 and lf.end_screen_seconds({"end_screen": 5}) == 5.0
    assert lf.end_screen_seconds({}) == 0.0
    for spec in (ROOT / "config/longform-tech").glob("*/spec.json"):
        assert json.loads(spec.read_text(encoding="utf-8")).get("end_screen", 5) == 5, spec


def test_replace_swaps_the_old_card_for_the_new_one(tmp_path, monkeypatch):
    folder, work = tmp_path / "spec", tmp_path / "work"
    folder.mkdir(), work.mkdir()
    (folder / "spec.json").write_text(json.dumps({"end_screen": 5}), encoding="utf-8")
    old = {"total": 12.0, "end_screen": 10.0, "scenes": [{"i": 0, "a": 0.0, "b": 2.0, "kind": "title", "ch": "c00"},
                                                        {"i": 1, "a": 2.0, "b": 12.0, "kind": "endscreen", "ch": "c00"}]}
    (work / "timeline.json").write_text(json.dumps(old), encoding="utf-8")
    sf.write(str(work / "voice.wav"), np.zeros(48000 * 12, dtype="float32"), 48000)
    for name in ("video.mp4", "master.wav", "final.mp4"):
        (work / name).write_bytes(b"old " + name.encode())
    drawn = {}
    monkeypatch.setattr(retrofit, "keyframe_at_or_before", lambda video, seconds: 30)
    monkeypatch.setattr(retrofit.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(lf, "copy_assets", lambda *a: None)
    monkeypatch.setattr(lf, "mix_audio", lambda *a: {})
    monkeypatch.setattr(lf, "check_final", lambda *a, **k: {"status": "PASS", "checks": []})
    monkeypatch.setattr(frames, "stage_page", lambda *a: work / "kit.html")
    monkeypatch.setattr(frames, "render_frames", lambda *a, **k: drawn.update(k))
    from tubeforge.media import finish
    monkeypatch.setattr(finish, "mux", lambda *a, **k: None)

    with pytest.raises(SystemExit):
        retrofit.main([str(folder), str(work)])
    assert retrofit.main([str(folder), str(work), "--replace"]) == 0

    new = json.loads((work / "timeline.json").read_text(encoding="utf-8"))
    assert new["total"] == 7.0 and new["end_screen"] == 5.0
    assert [s["kind"] for s in new["scenes"]] == ["title", "endscreen"] and new["scenes"][-1]["a"] == 2.0
    assert drawn["start"] == 1.0 and drawn["end"] == 7.0
    assert len(sf.read(str(work / "voice.wav"))[0]) == 48000 * 7
    assert (work / "video-pre-replace.mp4").read_bytes() == b"old video.mp4"
    assert json.loads((work / "timeline-pre-replace.json").read_text(encoding="utf-8"))["total"] == 12.0


@pytest.mark.skipif(not shutil.which(frames.CHROMIUM) and not Path(frames.CHROMIUM).exists(), reason="no Chromium")
@pytest.mark.parametrize("theme", ["black", "chalkboard-studio", "editorial-paper", "white-lab", "constellations", "circuit-obsidian", "blackboard"])
def test_end_screen_slots_pass_the_layout_audit_and_a_moved_slot_fails(tmp_path, theme):
    kit = ROOT / "src/tubeforge/rendering/tech/longform_kit.html"
    lf.copy_assets(ROOT, tmp_path, tmp_path)
    timeline = {"fps": 30, "total": 5.0, "theme": theme, "brand": "ProtoTech", "topic": "Dev Tools", "words": [], "sfx": [], "env": [0.0] * 150,
                "chapters": [], "story": None,
                "scenes": [{"i": 0, "a": 0.0, "b": 5.0, "kind": "endscreen", "ch": "c00", "chTitle": "",
                            "p": {"h": "Thanks for watching", "sub": "Subscribe for more Dev Tools"}}]}
    page = frames.stage_page(kit, tmp_path, "kit.html", {"BRAND": "ProtoTech", "TOPIC": "Dev Tools"})
    assert frames.audit_scenes(page, timeline, tmp_path) == []
    broken = page.read_text(encoding="utf-8").replace("810,455,300,300", "810,790,220,220")
    page.write_text(broken, encoding="utf-8")
    faults = " | ".join(frames.audit_scenes(page, timeline, tmp_path))
    assert "safe zone" in faults and "220x220" in faults
