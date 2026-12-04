"""Illustrated Cuts job wiring: request identity, registry, batch fields, request building, local producer. Fakes only."""
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tubeforge.batch_plans import BatchShort, apply_default_presets
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.core.errors import ProviderValidationError
from tubeforge.domain.contracts import ContentRequest, SourceReference, generation_request_key_payload
from tubeforge.pipeline import registry
from tubeforge.pipeline.illustrated_local import IllustratedLocalProducer
from tubeforge.scheduling.batch_requests import build_batch_request, build_illustrated_request

OLD_REQUEST_DUMP_SHA = "1586af83b122cbfbc372ad68d7b023b84ea0df594cd10055310d51d3a58587d3"   # measured on the code before audio_preset existed


def _old_request():
    return ContentRequest(topic="Shantanu and Ganga", angle="Why", target_duration_seconds=60, aspect_ratio="9:16", language="hi",
                          audience="general", prompt_version="m6-content-kahani-v1", voice_id="hf_beta",
                          sources=(SourceReference(source_id="s1", title="T", url="https://example.com/a"),))


def _sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def test_request_without_audio_preset_serializes_and_hashes_exactly_as_before():
    request = _old_request()
    dumped = request.model_dump(mode="json")
    assert "audio_preset" not in dumped
    assert _sha(dumped) == OLD_REQUEST_DUMP_SHA and _sha(generation_request_key_payload(request)) == OLD_REQUEST_DUMP_SHA
    # an old serialized request (no such key) loads and re-serializes to the same bytes
    again = ContentRequest.model_validate_json(json.dumps(dumped))
    assert again == request and again.model_dump_json() == request.model_dump_json() and again.audio_preset is None


def test_audio_preset_is_validated_serialized_and_not_part_of_script_identity():
    request = _old_request().model_copy(update={"audio_preset": "mahabharat-epic"})
    assert request.model_dump(mode="json")["audio_preset"] == "mahabharat-epic"
    assert _sha(generation_request_key_payload(request)) == OLD_REQUEST_DUMP_SHA   # same script reused under any preset
    with pytest.raises(ValueError):
        ContentRequest.model_validate({**_old_request().model_dump(mode="json"), "audio_preset": "Bad Id"})


def test_registry_selects_illustrated_and_leaves_the_rest_alone():
    illustrated = SimpleNamespace(prompt_version=registry.ILLUSTRATED_PROMPT)
    kahani = SimpleNamespace(prompt_version=registry.KAHANI_PROMPT)
    story = SimpleNamespace(prompt_version="m6-content-v8")
    assert registry.is_illustrated(illustrated) and not registry.is_illustrated(kahani) and not registry.is_illustrated(story)
    assert registry.is_local_reel(illustrated) and registry.is_local_reel(kahani) and not registry.is_local_reel(story)
    assert not registry.is_kahani(illustrated)
    assert registry.batch_profiles() == ("standard", "kahani", "illustrated")


def _settings(tmp_path):
    return Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'test.db'}"),
                    pipeline={"video_generation": {"default_preset": "shorts", "presets": {"shorts": {"aspect_ratio": "9:16", "duration_seconds": 60}}}})


def test_illustrated_batch_request_comes_from_the_style_and_audio_presets(tmp_path):
    settings = _settings(tmp_path)
    short = BatchShort(id="v", title="Bhishma", concept="The vow", style_preset="mahabharat-epic")
    assert short.profile == "illustrated" and short.audio_preset is None    # the preset selects the pipeline
    request = build_batch_request(short, settings)
    assert request == build_illustrated_request(short, settings)
    assert request.prompt_version == registry.ILLUSTRATED_PROMPT and request.language == "hi"
    assert request.visual_style == "illustrated-cuts" and request.audio_preset == "mahabharat-epic"
    assert request.voice_id and request.aspect_ratio == "9:16" and not request.exact_script
    own = build_batch_request(short.model_copy(update={"audio_preset": "standard", "voice_id": "hf_alpha"}), settings)
    assert own.audio_preset is None and own.voice_id == "hf_alpha"          # standard means no change: field omitted
    with pytest.raises(ValueError, match="between 30 and 90"):
        build_illustrated_request(short.model_copy(update={"length_s": 100}), settings)


def test_default_requests_are_unchanged_without_a_preset(tmp_path):
    settings = _settings(tmp_path)
    plain = build_batch_request(BatchShort(id="p", title="P", concept="c"), settings)
    assert plain.prompt_version != registry.ILLUSTRATED_PROMPT and plain.audio_preset is None
    assert "audio_preset" not in plain.model_dump(mode="json")
    kahani = build_batch_request(BatchShort(id="k", title="K", concept="c", profile="kahani", voice_id="hf_alpha"), settings)
    assert kahani.prompt_version == registry.KAHANI_PROMPT and kahani.audio_preset is None and kahani.visual_style != "illustrated-cuts"


def test_plan_level_presets_only_touch_shorts_without_their_own():
    shorts = [BatchShort(id="a", title="A", concept="c"), BatchShort(id="b", title="B", concept="c", profile="kahani"),
              BatchShort(id="c", title="C", concept="c", style_preset="mahabharat-epic", audio_preset="standard")]
    apply_default_presets(shorts, "mahabharat-epic", None)
    assert (shorts[0].profile, shorts[0].style_preset) == ("illustrated", "mahabharat-epic")
    assert shorts[1].profile == "kahani" and shorts[1].style_preset is None
    assert shorts[2].audio_preset == "standard"
    tech = [BatchShort(id="t", title="T", concept="c")]
    apply_default_presets(tech, "tech-explainer", "standard")
    assert tech[0].profile is None and tech[0].style_preset is None and tech[0].audio_preset is None
    with pytest.raises(ValueError, match="known:.*mahabharat-epic"):
        apply_default_presets(tech, "nope", None)
    with pytest.raises(ValueError, match="known:.*standard"):
        apply_default_presets(tech, None, "nope")


def test_batch_import_api_model_accepts_plan_level_presets():
    from tubeforge.api.batch import BatchImportRequest
    value = BatchImportRequest(markdown="x", profile="illustrated", style_preset="mahabharat-epic", audio_preset="mahabharat-epic")
    assert value.profile == "illustrated"


def _kokoro(tmp_path, present=True):
    model, voices = tmp_path / "k.onnx", tmp_path / "v.bin"
    if present:
        model.write_bytes(b"x"); voices.write_bytes(b"x")
    return SimpleNamespace(model_path=model, voices_path=voices)


def test_preflight_checks_kokoro_ffmpeg_and_the_sound_effect_pack(tmp_path, monkeypatch):
    with pytest.raises(ProviderValidationError, match="Kokoro model"):
        IllustratedLocalProducer(_kokoro(tmp_path, present=False), ffmpeg="ffmpeg").preflight()
    with pytest.raises(ProviderValidationError, match="FFmpeg"):
        IllustratedLocalProducer(_kokoro(tmp_path), ffmpeg="no-such-ffmpeg-binary").preflight()
    producer = IllustratedLocalProducer(_kokoro(tmp_path), ffmpeg="python3")     # any binary on PATH
    assert producer.preflight().id == "standard" and producer.preflight("mahabharat-epic").sfx_pack
    with pytest.raises(ProviderValidationError, match="audio preset|known"):
        producer.preflight("no-such-preset")
    monkeypatch.setattr("tubeforge.pipeline.illustrated_local.SFX_ROOT", tmp_path / "empty-sfx")
    with pytest.raises(ProviderValidationError, match="sound-effect pack"):
        producer.preflight("mahabharat-epic")
    assert producer.preflight().id == "standard"     # the plain mix needs no pack


def test_producer_picks_stills_and_passes_the_preset_and_setting_cap(tmp_path, monkeypatch):
    from tubeforge.core import runtime_settings
    from tubeforge.docu import images
    from tubeforge.pipeline import illustrated_short
    from tubeforge.media import voice
    seen = {}
    monkeypatch.setattr(illustrated_short, "produce", lambda plan, folder, **kw: seen.update(kw, folder=folder, plan=plan))
    monkeypatch.setattr(voice, "kokoro_tts", lambda *a, **kw: seen.setdefault("tts_kw", kw) and (lambda text, voice_id: None))
    store = runtime_settings.RuntimeSettings(tmp_path / "settings.json")
    monkeypatch.setattr(runtime_settings, "shared", lambda: store)
    plan = SimpleNamespace(scenes=[object(), object()])
    producer = IllustratedLocalProducer(_kokoro(tmp_path), ffmpeg="python3", stills_root=tmp_path / "stills", codex="python3")   # codex "available"
    producer(plan, [], tmp_path / "out", lambda: False, job_id="job1", audio_preset="mahabharat-epic")
    assert isinstance(seen["image_provider"], images.CodexImageProvider) and seen["max_images"] == 10
    assert seen["image_provider"].max_images == 10 and seen["audio_preset"] == "mahabharat-epic"
    store.update("illustrated.max_images", 3, "test", _settings(tmp_path))
    seen.clear()
    (tmp_path / "stills" / "job1").mkdir(parents=True)
    (tmp_path / "stills" / "job1" / "scene01.png").write_bytes(b"png" * 600)
    producer(plan, [], tmp_path / "out", lambda: False, job_id="job1")     # one of two: codex fills the gap, the existing one is reused
    assert isinstance(seen["image_provider"], images.CodexImageProvider) and seen["image_provider"].max_images == 3
    assert (tmp_path / "out" / "stills" / "scene01.png").stat().st_size == 1800
    (tmp_path / "stills" / "job1" / "scene02.jpg").write_bytes(b"jpg" * 600)
    producer(plan, [], tmp_path / "out", lambda: False, job_id="job1")
    assert isinstance(seen["image_provider"], images.FolderProvider) and seen["max_images"] == 3
    from tubeforge.rendering.shorts.encode import RenderCancelled
    with pytest.raises(RenderCancelled):
        producer(plan, [], tmp_path / "out", lambda: True)


def test_missing_pictures_without_codex_raise_stills_pending_not_a_failure(tmp_path):
    from tubeforge.core.errors import ProviderValidationError, StillsPending
    from tubeforge.pipeline.illustrated_local import stills_status
    plan = SimpleNamespace(scenes=[object()] * 3)
    producer = IllustratedLocalProducer(_kokoro(tmp_path), ffmpeg="python3", stills_root=tmp_path / "stills", codex="no-such-codex-binary")
    folder = tmp_path / "stills" / "j"
    folder.mkdir(parents=True)
    (folder / "scene02.png").write_bytes(b"x" * 2000)
    (folder / "scene03.png").write_bytes(b"x" * 10)      # too small to be a picture
    assert stills_status(tmp_path / "stills", "j", 3) == {"needed": 3, "ready": 1}
    assert stills_status(tmp_path / "stills", "absent", 3) == {"needed": 3, "ready": 0}
    with pytest.raises(StillsPending) as caught:
        producer(plan, [], tmp_path / "out", lambda: False, job_id="j")
    assert (caught.value.needed, caught.value.ready) == (3, 1) and isinstance(caught.value, ProviderValidationError)


def test_max_images_setting_is_registered_and_documented():
    from tubeforge.core import runtime_settings
    definition = next(d for d in runtime_settings.DEFINITIONS if d.key == "illustrated.max_images")
    assert definition.default(None) == 10 and definition.minimum == 1
    assert "illustrated.max_images" in (Path(__file__).parents[1] / "docs" / "settings.md").read_text(encoding="utf-8")
