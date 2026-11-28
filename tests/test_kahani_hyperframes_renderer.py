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
    assert {"at_word": "गरजी", "action": "flash"} in beats["4"] and any(b.get("text") == "कालपी" for b in beats["6"])


def test_unknown_templates_are_reported_before_any_render(render):
    assert hf.unsupported_templates(render.plan) == []
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    data["scenes"][2]["template"] = "journey"
    plan = KahaniPlan.model_validate(data)
    assert hf.unsupported_templates(plan) == ["journey"]


def test_reel_scenes_read_plan_beats_with_the_old_words_as_fallback():
    timeline = (REEL / "timeline.tsx").read_text(encoding="utf-8")
    assert "export function beatS(" in timeline and "from './beats'" in timeline
    assert json.loads(json.dumps({})) == {} and "const beats: Record<string, PlanBeat[]> = {};" in (REEL / "beats.ts").read_text(encoding="utf-8")
    for number in range(3, 8):
        assert "beatS(" in (REEL / "scenes" / f"Scene{number}.tsx").read_text(encoding="utf-8")
