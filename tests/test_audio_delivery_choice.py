"""Kahani audio is chosen per video (Studio audio style, `audio_delivery:` in a batch plan) and defaults to the reel delivery with sound effects."""
import json
import shutil

import pytest
from fastapi.testclient import TestClient

from tubeforge.api.app import DASHBOARD_HTML, create_app
from tubeforge.batch_plans import BatchShort, parse_batch
from tubeforge.core import runtime_settings as rs
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.domain.contracts import ContentRequest, SourceReference, generation_request_content, generation_request_key_payload
from tubeforge.media import delivery
from tubeforge.pipeline import kahani_short
from tubeforge.scheduling.batch_requests import build_kahani_request

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")
SOURCE = SourceReference(source_id="s1", url="https://example.org/a", title="A", excerpt="x")


def request(**extra):
    return ContentRequest(topic="Kahani", angle="a", target_duration_seconds=50, audience="general", language="hi",
                          prompt_version="m6-content-kahani-v1", sources=(SOURCE,), **extra)


def settings_for(tmp_path):
    return Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'test.db'}"),
                    pipeline={"video_generation": {"default_preset": "shorts", "presets": {"shorts": {"aspect_ratio": "9:16", "duration_seconds": 60}}}})


def test_an_unset_choice_is_invisible_to_writers_hashes_and_older_runners():
    plain = request()
    assert "audio_delivery" not in plain.model_dump() and "audio_delivery" not in plain.model_dump_json()
    chosen = request(audio_delivery="standard")
    assert chosen.model_dump(mode="json")["audio_delivery"] == "standard"                              # kept on the job so the worker can read it
    assert ContentRequest.model_validate_json(chosen.model_dump_json()).audio_delivery == "standard"  # and it survives storage
    for item in (plain, chosen):
        assert "audio_delivery" not in generation_request_content(item).model_dump(mode="json")        # never sent to a writer
        assert "audio_delivery" not in generation_request_key_payload(item)                            # never part of the paid-script cache key
    assert generation_request_key_payload(plain) == generation_request_key_payload(chosen)
    with pytest.raises(ValueError):
        request(audio_delivery="loud")


def test_the_default_is_the_reel_delivery_and_a_video_can_choose_either(tmp_path, monkeypatch):
    store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", store)
    assert delivery.current() is delivery.REEL                                                          # nothing configured: reel, with its sound effects
    assert delivery.REEL.beat_cues and not delivery.STANDARD.beat_cues
    assert delivery.named(None) is delivery.REEL and delivery.named("reel") is delivery.REEL and delivery.named("standard") is delivery.STANDARD
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth={"enabled": True})
    store.update("kahani.reel_delivery", False, "test", settings)
    assert delivery.named(None) is delivery.STANDARD and delivery.named("reel") is delivery.REEL       # a choice beats the default either way


def test_the_chime_no_longer_rings_on_place_labels():
    assert "chime" not in kahani_short.BEAT_CUES.values() and "place_label" not in kahani_short.BEAT_CUES


PLAN_MD = """# Batch

## Short one
```yaml
id: one
title: One
concept: A story
profile: kahani
{line}
```
"""


def test_a_batch_markdown_short_can_set_audio_and_it_reaches_the_kahani_request(tmp_path):
    for line, expected in (("audio_delivery: standard", "standard"), ("audio_delivery: reel", "reel"), ("", None)):
        plan = parse_batch(PLAN_MD.format(line=line))
        assert not plan.errors if hasattr(plan, "errors") else True
        short = plan.shorts[0]
        assert short.audio_delivery == expected
        built = build_kahani_request(short, settings_for(tmp_path))
        assert built.audio_delivery == expected
    legacy = BatchShort(id="x", title="X", concept="Y")
    assert "audio_delivery" not in legacy.model_dump(mode="json")                                      # existing shorts keep their identity byte for byte


def test_the_studio_form_offers_the_choice_with_my_default_selected_and_the_api_stores_it(tmp_path):
    for text in ('name="audio_delivery"', "My default (reel + effects)", "Reel: drone, effects, closing boom", "Standard: no sound effects"):
        assert text in DASHBOARD_HTML
    first_option = DASHBOARD_HTML.split('name="audio_delivery">', 1)[1].split("</option>", 1)[0]
    assert first_option == '<option value="">My default (reel + effects)'              # the first option (selected by default) follows Settings
    from tests.test_api_workflow import _migrate
    from tubeforge.core.config import VideoPresetConfig
    database = tmp_path / "studio.db"
    _migrate(database)
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{database}"))
    settings.pipeline.video_generation.presets["shorts"] = VideoPresetConfig(duration_seconds=45, minimum_duration_seconds=30, maximum_duration_seconds=120, aspect_ratio="9:16")
    with TestClient(create_app(settings)) as client:
        page = client.get("/").text
        assert "audio_delivery:d.get('audio_delivery')||null" in page                                   # the form sends it
        body = {"title": "Sanjeevani", "notes": ["Hanuman and the mountain"], "preset": "shorts", "duration_seconds": 45}
        default = client.post("/api/videos", json=body)
        chosen = client.post("/api/videos", json={**body, "title": "Sanjeevani two", "audio_delivery": "standard"})
        reel = client.post("/api/videos", json={**body, "title": "Sanjeevani three", "audio_delivery": "reel"})
        bad = client.post("/api/videos", json={**body, "title": "Sanjeevani four", "audio_delivery": "loud"})
        assert default.status_code == chosen.status_code == reel.status_code == 201 and bad.status_code == 422
        jobs = client.app.state.runtime.jobs
        assert jobs.get(default.json()["id"]).request.audio_delivery is None                            # nothing chosen: follow Settings (reel)
        assert jobs.get(chosen.json()["id"]).request.audio_delivery == "standard"
        assert jobs.get(reel.json()["id"]).request.audio_delivery == "reel"


@needs_ffmpeg
def test_a_produced_short_follows_the_choice_not_just_the_setting(tmp_path, monkeypatch):
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.rendering.kahani.schema import KahaniPlan
    monkeypatch.setattr(delivery, "current", lambda: delivery.REEL)                                       # the operator default is reel
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    standard = kahani_short.produce(plan, tmp_path / "standard", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480, audio_delivery="standard")
    reel = kahani_short.produce(plan, tmp_path / "reel", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480)
    assert standard.report["delivery"] == "standard" and reel.report["delivery"] == "reel"
    plain = json.loads(standard.audio_provenance.read_text())
    assert not plain["sound_effects"] and not plain["sfx_enabled"]
    effects = json.loads(reel.audio_provenance.read_text())
    assert effects["sfx_enabled"] and any(e["cue"] == "closing-boom" for e in effects["sound_effects"])
