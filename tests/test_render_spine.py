"""The shared production spine (docs/render-spine.md): registry routing, moved-module aliases, shared voice, mix and finish."""
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from tubeforge.pipeline import registry


def test_registry_routes_every_request_kind():
    assert registry.key_for(prompt_version="m6-content-v8") == "story"
    assert registry.key_for(prompt_version=None) == "story"
    assert registry.key_for(prompt_version=registry.KAHANI_PROMPT) == "kahani"
    assert registry.key_for(prompt_version=registry.LONG_FORM_PROMPT) == "long-form"
    assert registry.key_for(prompt_version="m6-content-v8", production_mode="source_clip") == "clips"
    assert registry.key_for(prompt_version="m6-content-v3", retired=frozenset({"m6-content-v3"})) == "legacy-boxes"
    request = SimpleNamespace(prompt_version=registry.KAHANI_PROMPT, production_mode="generated")
    assert registry.is_kahani(request) and registry.for_request(request).renderer.startswith("rendering/kahani")


def test_registry_constants_match_the_profiles_that_define_them():
    from tubeforge.providers.content.youtube_skills import KAHANI_PROFILE
    assert registry.KAHANI_PROMPT == KAHANI_PROFILE


def test_registry_is_honest_about_what_new_jobs_can_choose():
    keys = [item.key for item in registry.PIPELINES]
    assert len(keys) == len(set(keys))
    assert not registry.spec("legacy-boxes").selectable and registry.spec("legacy-boxes").status == "retired"
    assert not registry.spec("docu").selectable and registry.spec("docu").status == "cli only"
    assert registry.spec("long-form").status == "script only"
    summary = registry.summary()
    assert set(summary["shared_stages"]["master"]) >= {"story", "kahani", "docu"}
    assert "clips" not in summary["shared_stages"].get("master", [])   # the clips engine keeps its own media code


def test_moved_modules_are_the_same_objects_under_both_names():
    from tubeforge.media import mastering, word_timing
    from tubeforge.rendering.kahani import alignment as old_alignment
    from tubeforge.rendering.kahani import mastering as old_mastering
    assert old_mastering is mastering and old_alignment is word_timing
    assert sys.modules["tubeforge.rendering.kahani.mastering"] is mastering


def test_shared_kokoro_engine_loads_once_per_model_and_reloads_on_change(tmp_path, monkeypatch):
    from tubeforge.media import voice
    built = []

    class Runtime:
        def __init__(self, *paths):
            built.append(paths)

        def create(self, text, *, voice, speed, lang):
            return [0.1, -0.1] * 100, 24000

    monkeypatch.setitem(sys.modules, "kokoro_onnx", SimpleNamespace(Kokoro=Runtime))
    voice.clear_cache()
    model, voices = tmp_path / "m.onnx", tmp_path / "v.bin"
    model.write_bytes(b"one")
    voices.write_bytes(b"pack")
    first = voice.kokoro_tts(model, voices, lang="hi")
    voice.kokoro_tts(model, voices, speed=1.2)
    assert len(built) == 1
    samples, rate = first("नमस्ते", "hm_omega")
    assert rate == 24000 and samples.dtype == np.float32
    model.write_bytes(b"a different model")
    voice.engine(model, voices)
    assert len(built) == 2
    voice.clear_cache()


def test_language_follows_the_voice_id():
    from tubeforge.media.voice import language_for
    assert language_for("hm_omega") == "hi" and language_for("hf_alpha") == "hi"
    assert language_for("bf_emma") == "en-gb" and language_for("af_bella") == "en-us"


def test_kahani_tts_uses_the_shared_engine(tmp_path, monkeypatch):
    from tubeforge.media import voice
    from tubeforge.pipeline import kahani_short
    calls = []

    class Runtime:
        def __init__(self, *paths):
            pass

        def create(self, text, *, voice, speed, lang):
            calls.append((voice, speed, lang))
            return [0.0] * 10, 24000

    monkeypatch.setitem(sys.modules, "kokoro_onnx", SimpleNamespace(Kokoro=Runtime))
    voice.clear_cache()
    (tmp_path / "m").write_bytes(b"m")
    (tmp_path / "v").write_bytes(b"v")
    kahani_short.kokoro_hindi_tts(tmp_path / "m", tmp_path / "v")("एक", "hf_alpha")
    assert calls == [("hf_alpha", 1.08, "hi")]
    voice.clear_cache()


def test_narration_mix_polishes_normalises_and_places_the_bed(monkeypatch):
    from tubeforge.media import mastering, mix
    filters = []
    monkeypatch.setattr(mastering, "polish_voice", lambda v, r, **k: v * 3.0)
    monkeypatch.setattr(mastering, "ffmpeg_filter", lambda v, r, af, **k: filters.append(af) or v)
    monkeypatch.setattr(mastering, "place_bed", lambda bed, v, r, **k: (bed * 0.1, {"bed_scale": 0.1}))
    voice = np.sin(np.linspace(0, 40, 4800)).astype(np.float32) * 0.2
    result = mix.narration_mix(voice, 48000, np.ones(4800, np.float32))
    assert abs(float(np.max(np.abs(result.voice))) - mix.VOICE_PEAK) < 1e-6
    assert np.allclose(result.mix, result.voice + 0.1) and result.info == {"bed_scale": 0.1} and not filters
    narrator = mix.narration_mix(voice, 48000, None, narrator_compression=True)
    assert narrator.bed is None and filters == [mix.NARRATOR_COMPRESSION]


def test_master_or_glue_retries_once_with_glue_compression(tmp_path, monkeypatch):
    from tubeforge.media import mastering, mix
    attempts = []

    def master(raw, final, **kwargs):
        attempts.append(raw.name)
        if len(attempts) == 1:
            raise RuntimeError("master is outside the QA contract: -17.00 LUFS, -3.00 dBTP")
        return {"mastering": "two-pass"}

    monkeypatch.setattr(mastering, "master_two_pass", master)
    monkeypatch.setattr(mix.subprocess, "run", lambda command, **kwargs: (tmp_path / "mix-leveled.wav").write_bytes(b"x"))
    report = mix.master_or_glue(tmp_path / "mix-raw.wav", tmp_path / "mix.wav")
    assert attempts == ["mix-raw.wav", "mix-leveled.wav"] and report["glue_compression"] == mix.GLUE_COMPRESSION
    assert not (tmp_path / "mix-leveled.wav").exists()


def test_master_or_glue_never_retries_a_cancellation(tmp_path, monkeypatch):
    from tubeforge.media import mastering, mix
    monkeypatch.setattr(mastering, "master_two_pass", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("mastering cancelled before promotion")))
    with pytest.raises(RuntimeError, match="cancelled"):
        mix.master_or_glue(tmp_path / "raw.wav", tmp_path / "mix.wav")


@pytest.mark.parametrize("lufs,peak,ok", [(-14.0, -2.0, True), (-15.0, -1.5, True), (-15.2, -2.0, False), (-12.9, -2.0, False), (-14.0, -1.4, False)])
def test_shorts_gate(lufs, peak, ok):
    from tubeforge.media.finish import within_shorts_gate
    assert within_shorts_gate({"input_i": lufs, "input_tp": peak}) is ok


def test_pipelines_api_requires_login_and_the_settings_page_shows_the_panel(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from tubeforge.api.app import create_app
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    from tubeforge.db.models import Base
    from tubeforge.db.session import create_database

    monkeypatch.setattr(rs, "_shared", rs.RuntimeSettings(tmp_path / "runtime-settings.json"))
    settings = Settings(app=AppConfig(name="test", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"),
                        auth=AuthConfig(enabled=True))
    db = create_database(settings.database)
    Base.metadata.create_all(db.engine)
    client = TestClient(create_app(settings))
    with client:
        assert client.get("/api/pipelines").status_code == 401
        client.app.state.runtime.auth.create_admin("operator", "correct-horse-battery-staple")
        client.post("/login", json={"username": "operator", "password": "correct-horse-battery-staple"})
        data = client.get("/api/pipelines").json()
        assert [p["key"] for p in data["pipelines"]] == [p.key for p in registry.PIPELINES]
        page = client.get("/settings").text
        assert 'id="pipelinesPanel"' in page and "/api/pipelines" in page
    db.dispose()


def test_docu_make_render_wires_every_shared_audio_hook(tmp_path, monkeypatch):
    """Drive ``docu_make.py render`` with fakes and call each hook it hands to docu.run (a missing import broke it once)."""
    import argparse
    import importlib.util
    from pathlib import Path

    from tubeforge.docu import run as docu_run
    from tubeforge.media import mastering

    spec_ = importlib.util.spec_from_file_location("docu_make", Path(__file__).resolve().parents[1] / "scripts" / "docu_make.py")
    module = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(module)
    monkeypatch.setattr(module, "load_plan", lambda path: SimpleNamespace(title="A test film"))
    monkeypatch.setattr(mastering, "polish_voice", lambda v, r, **k: v)
    monkeypatch.setattr(mastering, "ffmpeg_filter", lambda v, r, af, **k: v)
    monkeypatch.setattr(mastering, "resample_soxr", lambda x, a, b, **k: x)
    monkeypatch.setattr(mastering, "place_bed", lambda bed, v, r, **k: (bed[: len(v)] * 0.1, {}))
    monkeypatch.setattr(mastering, "master_two_pass", lambda raw, final, **k: {"mastering": "fake"})
    seen = {}

    def fake_run(plan, out, *, tts, resample, master, polish, **kwargs):
        samples, rate = tts("one two three", "hm_omega")
        seen["resampled"] = len(resample(samples, rate, 48_000))
        mix, stem = polish(np.full(4800, 0.1, np.float32), 48_000)
        seen["mix"], seen["stem"] = mix.shape, stem.shape
        seen["master"] = master(tmp_path / "raw.wav", tmp_path / "mix.wav")
        seen["watermark"] = kwargs.get("watermark")        # off unless --watermark / --watermark-text is given
        return SimpleNamespace(report={}, final=out / "final.mp4")

    monkeypatch.setattr(docu_run, "run", fake_run)
    args = argparse.Namespace(plan=tmp_path / "plan.json", out=tmp_path, fake_voice=True, no_whisper=True, no_captions=True, no_music=False,
                              music=None, provider="placeholder", allow_short=True, draft=False, portrait=True, min_seconds=10,
                              max_seconds=300, music_credit="", speed=1.0, lang=None, kokoro_model=None, voices=None,
                              max_images=1, workers=1, codex="codex", watermark=False, watermark_text=None, watermark_position="top-left")
    assert module.cmd_render(args) == 0 and seen.get("watermark", "unset") is None
    assert seen["resampled"] > 0 and seen["mix"] == (4800,) and seen["stem"] == (4800,) and seen["master"] == {"mastering": "fake"}


def test_batch_and_series_profiles_come_from_the_registry():
    from typing import get_args

    from tubeforge.batch_plans import BatchShort
    allowed = {value for value in get_args(BatchShort.model_fields["profile"].annotation) if isinstance(value, str)}
    for arg in get_args(BatchShort.model_fields["profile"].annotation):
        allowed |= {value for value in get_args(arg) if isinstance(value, str)}
    assert allowed == set(registry.batch_profiles()) == {"standard", "kahani", "illustrated"}   # a new batch profile must be a registry entry
    assert registry.for_batch_profile(None).key == "story" and registry.for_batch_profile("kahani").key == "kahani"
    assert registry.for_batch_profile("illustrated").key == "illustrated"
    with pytest.raises(KeyError):
        registry.for_batch_profile("docu")


def test_master_corrects_a_quiet_first_pass_and_leaves_a_passing_one_alone(tmp_path, monkeypatch):
    from tubeforge.media import mastering

    def fake_run(command, **kwargs):
        Path(command[-1]).write_bytes(b"x")

    def scripted(measurements):
        items = iter(measurements)
        return lambda *a, **k: next(items)

    from pathlib import Path
    monkeypatch.setattr(mastering, "_run", fake_run)
    raw = tmp_path / "raw.wav"
    raw.write_bytes(b"x")
    base = {"input_lra": 3.0, "input_thresh": -25.0, "target_offset": 0.3}
    first = {"input_i": -16.0, "input_tp": -2.0, **base}
    monkeypatch.setattr(mastering.loudness, "analyze", scripted([first, {**base, "input_i": -14.0, "input_tp": -2.0}]))
    plain = mastering.master_two_pass(raw, tmp_path / "plain.wav", rate=48_000)
    assert "corrections" not in plain and (tmp_path / "plain.wav").exists()
    monkeypatch.setattr(mastering.loudness, "analyze", scripted([first, {**base, "input_i": -15.6, "input_tp": -1.9},
                                                                 {**base, "input_i": -14.6, "input_tp": -1.6},
                                                                 {**base, "input_i": -14.4, "input_tp": -2.2}]))
    fixed = mastering.master_two_pass(raw, tmp_path / "fixed.wav", rate=48_000)
    assert [c["ceiling"] for c in fixed["corrections"]] == [0.74, 0.68] and fixed["mastered_measurement"]["input_i"] == -14.4
    monkeypatch.setattr(mastering.loudness, "analyze", scripted([first, {**base, "input_i": -15.6, "input_tp": -1.9}] +
                                                                [{**base, "input_i": -15.4, "input_tp": -1.9}] * 3))
    with pytest.raises(RuntimeError, match="outside the QA contract"):
        mastering.master_two_pass(raw, tmp_path / "never.wav", rate=48_000)
    assert not (tmp_path / "never.wav").exists()


def test_master_near_a_contract_edge_is_corrected_towards_the_target_and_never_made_worse(tmp_path, monkeypatch):
    from pathlib import Path

    from tubeforge.media import mastering
    monkeypatch.setattr(mastering, "_run", lambda command, **kwargs: Path(command[-1]).write_bytes(b"x"))
    raw = tmp_path / "raw.wav"
    raw.write_bytes(b"x")
    base = {"input_lra": 3.0, "input_thresh": -25.0, "target_offset": 0.3}
    first = {"input_i": -16.0, "input_tp": -2.0, **base}

    def scripted(measurements):
        items = iter(measurements)
        monkeypatch.setattr(mastering.loudness, "analyze", lambda *a, **k: next(items))

    # -14.97 is inside the contract but a hair from the -15 edge (a deep male Hindi voice did this): corrected to -14.1
    scripted([first, {**base, "input_i": -14.97, "input_tp": -2.4}, {**base, "input_i": -14.1, "input_tp": -2.2}])
    fixed = mastering.master_two_pass(raw, tmp_path / "fixed.wav", rate=48_000)
    assert fixed["mastered_measurement"]["input_i"] == -14.1 and len(fixed["corrections"]) == 1 and "measured gain" in fixed["mastering"]
    # the corrections do not get closer, so the original (inside the contract) is kept, not replaced by something worse
    scripted([first, {**base, "input_i": -14.9, "input_tp": -2.4}] + [{**base, "input_i": -15.3, "input_tp": -2.3}] * 3)
    kept = mastering.master_two_pass(raw, tmp_path / "kept.wav", rate=48_000)
    assert kept["mastered_measurement"]["input_i"] == -14.9 and kept["mastering"] == "alimiter then two-pass linear loudnorm" and len(kept["corrections"]) == 3
    assert (tmp_path / "kept.wav").exists() and not list(tmp_path.glob("*.best.wav")) and not list(tmp_path.glob("*.corrected.wav"))
    # comfortably inside: untouched, and nothing extra is run
    scripted([first, {**base, "input_i": -14.3, "input_tp": -2.1}])
    plain = mastering.master_two_pass(raw, tmp_path / "plain.wav", rate=48_000)
    assert "corrections" not in plain and plain["mastered_measurement"]["input_i"] == -14.3
