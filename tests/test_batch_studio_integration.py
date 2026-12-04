"""The topic-pack markdown must route through the real batch parser to the right pipeline for each preset."""
import pytest

from tubeforge.api.batch_queue import build_topic_pack_markdown
from tubeforge.batch_plans import parse_batch
from tubeforge.domain.style_presets import get_preset


def test_mahabharat_preset_routes_to_illustrated_profile_and_audio():
    markdown, items = build_topic_pack_markdown(3, [], preset=get_preset("mahabharat-epic"))
    plan = parse_batch(markdown)
    assert not plan.errors and len(plan.shorts) == len(items) == 3
    for short in plan.shorts:
        assert short.profile == "illustrated"
        assert short.style_preset == "mahabharat-epic" and short.audio_preset == "mahabharat-epic"
        assert short.visual_style == "illustrated-cuts"


@pytest.mark.parametrize("preset_id", ["standard", "tech-explainer"])
def test_other_presets_do_not_become_illustrated(preset_id):
    markdown, _ = build_topic_pack_markdown(2, [], preset=get_preset(preset_id))
    plan = parse_batch(markdown)
    assert not plan.errors
    assert all(short.profile != "illustrated" for short in plan.shorts)


def test_no_preset_keeps_todays_plan_untouched():
    markdown, _ = build_topic_pack_markdown(2, [], preset=None)
    assert "style_preset" not in markdown and "audio_preset" not in markdown
    assert all(short.profile != "illustrated" for short in parse_batch(markdown).shorts)


def test_video_brief_accepts_style_preset_and_refuses_illustrated():
    from pydantic import ValidationError
    from tubeforge.api.app import VideoBriefRequest
    ok = VideoBriefRequest(title="t", notes=("n",), style_preset="tech-explainer")
    assert ok.style_preset == "tech-explainer"
    assert VideoBriefRequest(title="t", notes=("n",)).style_preset is None      # absent = today's behaviour
    with pytest.raises(ValidationError):
        VideoBriefRequest(title="t", notes=("n",), style_preset="Bad Id")
