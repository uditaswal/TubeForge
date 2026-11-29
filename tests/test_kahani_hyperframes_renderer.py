import json
from pathlib import Path

import numpy as np
import pytest

from tests.test_kahani_pipeline import SOURCES, fake_tts
from tubeforge.pipeline import kahani_short
from tubeforge.rendering.kahani import hyperframes_renderer as hf
from tubeforge.rendering.kahani.schema import KahaniPlan

FIXTURE = Path(__file__).parent / "fixtures" / "scripts" / "kahani_good.json"
REEL = Path(__file__).resolve().parents[1] / "reels" / "rani-lakshmibai" / "src"


@pytest.fixture(scope="module")
def render(tmp_path_factory):
    captured = {}

    def capture(render_plan, silent):
        captured["render"] = render_plan
        kahani_short.stub_renderer(render_plan, silent)

    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    kahani_short.produce(plan, tmp_path_factory.mktemp("k") / "short", sources=SOURCES, tts=fake_tts, renderer=capture, width=270, height=480)
    return captured["render"]


def test_timeline_has_the_shape_timeline_tsx_reads(render):
    timeline = hf.reel_timeline(render)
    assert [s["tod"] for s in timeline["scenes"]][:3] == ["dusk", "dusk", "night"] and timeline["characters"][0]["rig"] == "queen"
    assert timeline["fps"] == 30 and timeline["totalFrames"] == round(render.duration * 30)
    scenes = timeline["scenes"]
    assert [s["id"] for s in scenes] == list(range(1, 8)) and scenes[0]["from"] == 0 and scenes[-1]["to"] == timeline["totalFrames"]
    assert all(a["to"] == b["from"] for a, b in zip(scenes, scenes[1:]))
    assert all(set(s) >= {"id", "name", "from", "to", "voiceStart", "voiceEnd"} for s in scenes)
    words = timeline["words"]
    assert words and all(set(w) == {"word", "start", "end", "hl", "scene"} for w in words)
    assert [w["start"] for w in words] == sorted(w["start"] for w in words) and {w["scene"] for w in words} == set(range(1, 8))
    assert any(w["hl"] for w in words)


def test_beats_follow_the_plan_by_one_based_scene(render):
    beats = hf.reel_beats(render.plan)
    assert set(beats) == {str(i) for i in range(1, 8)}
    assert {"at_word": "", "action": "scene_label", "text": "झाँसी का किला"} in beats["1"]
    assert any(b["action"] == "scene_label" and "१८२८" in b["text"] for b in beats["7"])
    assert {"at_word": "गरजी", "action": "flash"} in beats["4"] and any(b.get("text") == "कालपी" for b in beats["6"])


def test_unknown_templates_are_reported_before_any_render(render):
    assert hf.unsupported_templates(render.plan) == []
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data["scenes"][2]["template"] = "journey"
    assert hf.unsupported_templates(KahaniPlan.model_validate(data)) == []        # journey is implemented (SceneJourney.tsx)
    assert set(hf.TEMPLATE_NAMES) == {"hero_entry", "court", "vigil", "confrontation", "muster", "battle", "journey", "legacy"}


def test_reel_scenes_read_plan_beats_with_the_old_words_as_fallback():
    timeline = (REEL / "timeline.tsx").read_text(encoding="utf-8")
    assert "export function beatS(" in timeline and "from './beats'" in timeline
    assert json.loads(json.dumps({})) == {} and "const beats: Record<string, PlanBeat[]> = {};" in (REEL / "beats.ts").read_text(encoding="utf-8")
    assert "planLabel(no," in (REEL / "scenes" / "Scene1.tsx").read_text(encoding="utf-8") and "planLabel(no," in (REEL / "scenes" / "Scene7.tsx").read_text(encoding="utf-8")
    assert "SceneJourney" in (REEL / "Reel.tsx").read_text(encoding="utf-8") and (REEL / "scenes" / "SceneJourney.tsx").is_file()   # template-driven reel
    assert "useSkyOverride" in (REEL / "art" / "Env.tsx").read_text(encoding="utf-8") and "TodCtx.Provider" in (REEL / "Reel.tsx").read_text(encoding="utf-8")   # native sky per time of day
    for number in range(3, 8):
        assert "beatS(" in (REEL / "scenes" / f"Scene{number}.tsx").read_text(encoding="utf-8")


def test_render_budget_setting_reaches_the_render_call(render, tmp_path, monkeypatch):
    from subprocess import CompletedProcess

    from tubeforge.core import runtime_settings
    from tubeforge.core.config import AppConfig, DatabaseConfig, Settings

    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"))
    store = runtime_settings.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(runtime_settings, "shared", lambda: store)
    seen = {}
    monkeypatch.setattr(hf.cli, "_run", lambda *a, **k: CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(hf.cli, "check", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(hf.cli, "render", lambda project, output, **k: seen.update(k))
    renderer = hf.HyperFramesRenderer(node_path=str(tmp_path), keep_project=tmp_path / "project")
    renderer(render, tmp_path / "silent.mp4")
    assert seen["timeout"] == 1800.0
    store.update("kahani.render_timeout_seconds", 321, "test", settings)
    renderer(render, tmp_path / "silent.mp4")
    assert seen["timeout"] == 321.0
    assert hf.HyperFramesRenderer(timeout=99.0).effective_timeout() == 99.0           # an explicit value still wins
    with __import__("pytest").raises(runtime_settings.SettingError):
        store.update("kahani.render_timeout_seconds", 5, "test", settings)


def test_a_plan_without_a_queen_is_drawn_on_the_cast_driven_stage(render):
    assert hf.uses_stage(render.plan) is False                                       # the Rani fixture keeps its bespoke templates
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data["characters"] = [c for c in data["characters"] if c["rig"] != "queen"] + [
        {"id": "hanuman", "display_name": "हनुमान जी", "rig": "man", "palette": {"garment": "#E8801E", "accent": "#FFD060", "skin": "#D98A4A", "hair": "#3A2414"}, "respectful": True}]
    for scene in data["scenes"]:
        scene["cast"] = [{"character_id": "hanuman", "position": "centre", "expression": "calm", "pose": "stand"}]
    plan = KahaniPlan.model_validate(data)
    assert hf.uses_stage(plan) is True
    import dataclasses
    timeline = hf.reel_timeline(dataclasses.replace(render, plan=plan))
    assert {s["name"] for s in timeline["scenes"]} == {"stage"} and timeline["scenes"][0]["tpl"] == "hero_entry"
    assert timeline["scenes"][0]["cast"][0] == {"id": "hanuman", "rig": "man", "position": "centre", "expression": "calm", "pose": "stand"}
    assert "vanara" in next(c for c in timeline["characters"] if c["id"] == "hanuman")["traits"]


def test_build_and_render_receive_the_same_cancellation_check(tmp_path, monkeypatch):
    from subprocess import CompletedProcess
    from types import SimpleNamespace

    callback = lambda: False
    calls = []
    monkeypatch.setattr(hf, 'unsupported_templates', lambda plan: [])
    monkeypatch.setattr(hf, 'reel_timeline', lambda render: {})
    monkeypatch.setattr(hf, 'reel_beats', lambda plan: {})
    monkeypatch.setattr(hf.cli, '_run', lambda *a, **kw: calls.append(('build', kw['cancelled'])) or CompletedProcess(a, 0, '', ''))
    monkeypatch.setattr(hf.cli, 'check', lambda *a, **kw: calls.append(('check', kw['cancelled'])))
    monkeypatch.setattr(hf.cli, 'render', lambda *a, **kw: calls.append(('render', kw['cancelled'])))
    renderer = hf.HyperFramesRenderer(node_path=str(tmp_path), keep_project=tmp_path / 'project', cancelled=callback)
    renderer(SimpleNamespace(plan=object(), duration=30.0, fps=30), tmp_path / 'silent.mp4')
    assert calls == [('build', callback), ('check', callback), ('render', callback)]
