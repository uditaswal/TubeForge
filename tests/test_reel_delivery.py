"""The reel delivery preset (docs/reference-audio-analysis.md): drone bed, closing boom, tight timing, the Settings switch and the QA checks."""
import importlib.util
import json
import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from tubeforge.media import delivery

ROOT = Path(__file__).resolve().parents[1]
SR = 48_000


def shares(signal, bands, rate=SR):
    spectrum = np.abs(np.fft.rfft(signal * np.hanning(len(signal)))) ** 2
    freqs = np.fft.rfftfreq(len(signal), 1 / rate)
    total = spectrum[(freqs >= 30) & (freqs < 16_000)].sum()
    return [spectrum[(freqs >= lo) & (freqs < hi)].sum() / total for lo, hi in bands]


# --- the synthesized sounds -------------------------------------------------------------------------------------------

def test_boom_is_a_deep_full_scale_hit_that_starts_clean_and_fades_out():
    hit = delivery.boom(SR)
    assert len(hit) == int(delivery.BOOM_SECONDS * SR) and hit.dtype == np.float32 and np.isfinite(hit).all()
    assert float(np.max(np.abs(hit))) == pytest.approx(0.95, abs=0.01)
    assert abs(float(hit[0])) < 0.01 and abs(float(hit[-1])) < 0.01                      # no click at either end
    below_200, = shares(hit, [(30, 200)])
    assert below_200 > 0.90                                                               # measured on the reference: 95 % under 200 Hz
    spectrum = np.abs(np.fft.rfft(hit)) ** 2
    centroid = float((np.fft.rfftfreq(len(hit), 1 / SR) * spectrum).sum() / spectrum.sum())
    assert 70 < centroid < 170                                                            # reference: 121 Hz
    rms = lambda a: float(np.sqrt(np.mean(a ** 2)))
    assert rms(hit[int(0.8 * SR):]) < 0.2 * rms(hit[: int(0.3 * SR)])                     # held, then dropped
    assert np.array_equal(hit, delivery.boom(SR))                                         # deterministic


def test_drone_bed_is_deterministic_low_and_quiet():
    bed = delivery.drone_bed(SR * 6, SR)
    assert len(bed) == SR * 6 and np.array_equal(bed, delivery.drone_bed(SR * 6, SR))
    assert float(np.max(np.abs(bed))) == pytest.approx(0.12, abs=0.005) and abs(float(bed[0])) < 0.01   # fades in
    sub, low, upper = shares(bed, [(30, 120), (120, 500), (500, 16_000)])
    assert sub > 0.35 and sub + low > 0.85 and upper < 0.15                               # the reference has 10 % of its energy under 120 Hz; the drone leads with it
    spectrum = np.abs(np.fft.rfft(bed[SR:SR * 5])) ** 2
    freqs = np.fft.rfftfreq(len(bed[SR:SR * 5]), 1 / SR)
    assert 70 < freqs[np.argmax(spectrum * (freqs > 50) * (freqs < 200))] < 76            # D2


def test_the_closing_is_true_silence_then_the_boom_and_the_bed_fades_to_nothing():
    tail = delivery.closing(SR, 0.5)
    assert len(tail) == int((0.5 + delivery.BOOM_SECONDS) * SR) and not tail[: int(0.5 * SR)].any()
    assert float(np.max(np.abs(tail[int(0.5 * SR):]))) > 0.9
    bed = np.full(SR * 3, 0.1, np.float32)
    faded = delivery.fade_bed_tail(bed, SR, voice_tail_s=0.8, fade_s=0.6)
    assert faded[-1] == 0.0 and faded[: SR * 2].min() == pytest.approx(0.1) and not np.array_equal(faded, bed)
    assert np.array_equal(bed, np.full(SR * 3, 0.1, np.float32))                           # the input is not modified
    assert np.array_equal(delivery.fade_bed_tail(bed, SR, 0.2, 0.6)[:-int(0.2 * SR)], bed[:-int(0.2 * SR)])   # never fades before the last word


def test_presets_differ_only_where_the_reference_does():
    assert delivery.STANDARD.line_gap_s == 0.30 and delivery.STANDARD.scene_gap_s == 0.55 and delivery.STANDARD.tail_extra_s == 0
    assert delivery.REEL.line_gap_s < delivery.STANDARD.line_gap_s and delivery.REEL.scene_gap_s < delivery.STANDARD.scene_gap_s
    assert delivery.REEL.drone and delivery.REEL.closing_boom and delivery.REEL.bed_below_voice_db < 20
    assert delivery.REEL.tail_extra_s == pytest.approx(delivery.REEL.closing_silence_s + delivery.BOOM_SECONDS)


# --- the Settings switch ----------------------------------------------------------------------------------------------

def test_the_setting_chooses_the_delivery_and_defaults_to_the_reel(tmp_path, monkeypatch):
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", store)
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))
    assert delivery.current() is delivery.REEL                      # the default since 3 Dec: reel audio with its sound effects
    store.update("kahani.reel_delivery", False, "test", settings)
    assert delivery.current() is delivery.STANDARD
    store.reset("kahani.reel_delivery", "test", settings)
    assert delivery.current() is delivery.REEL
    with pytest.raises(rs.SettingError):
        store.update("kahani.reel_delivery", 1, "test", settings)


# --- Kahani production ------------------------------------------------------------------------------------------------

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")


def _produce(tmp_path, name, reel, monkeypatch):
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    monkeypatch.setattr(delivery, "current", lambda: delivery.REEL if reel else delivery.STANDARD)
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    return kahani_short.produce(plan, tmp_path / name, sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480)


@needs_ffmpeg
def test_reel_delivery_is_shorter_ends_with_silence_then_a_boom_and_stays_inside_the_loudness_gate(tmp_path, monkeypatch):
    standard = _produce(tmp_path, "standard", False, monkeypatch)
    reel = _produce(tmp_path, "reel", True, monkeypatch)
    assert reel.report["delivery"] == "reel" and standard.report["delivery"] == "standard"
    voice_standard = sf.info(str(standard.final.parent / "reference" / "mix" / "voice.wav")).duration
    voice_reel = sf.info(str(reel.final.parent / "reference" / "mix" / "voice.wav")).duration
    assert voice_reel < voice_standard - 1.0                                                # tighter lines and scenes
    mix, rate = sf.read(reel.final.parent / "reference" / "mix" / "mix.wav", dtype="float32")
    assert len(mix) / rate == pytest.approx(voice_reel + delivery.REEL.tail_extra_s, abs=0.1)
    tail = mix[-int((delivery.BOOM_SECONDS + 0.45) * rate):]
    assert np.max(np.abs(tail[: int(0.3 * rate)])) < 0.003                                  # true silence before the hit
    assert np.max(np.abs(tail[int(0.5 * rate):])) > 0.1                                     # then the hit
    assert -15.0 <= reel.report["lufs"] <= -13.0 and reel.report["true_peak_db"] <= -1.5   # the Shorts gate still holds with the boom in
    provenance = json.loads(reel.audio_provenance.read_text())
    assert provenance["delivery"] == "reel" and provenance["sfx_enabled"] and provenance["sound_effects"][-1]["cue"] == "closing-boom"
    cues = [e for e in provenance["sound_effects"] if e["cue"] != "closing-boom"]
    assert cues and all(e["at_seconds"] <= len(mix) / rate - delivery.REEL.tail_extra_s for e in cues)       # beat cues sit inside the voice, never in the closing
    assert all(any(item["asset"] == f"sfx:{e['cue']}" and item["mode"] == "licensed" and item["license"] for item in provenance["audio_licenses"]) for e in cues)
    assert any(item["asset"] == "sfx:closing-boom" and item["mode"] == "synthesized" for item in provenance["audio_licenses"])
    assert provenance["music"]["mood"] == "reel-drone"
    timeline = json.loads(reel.timeline.read_text())
    assert timeline["duration"] == pytest.approx(len(mix) / rate, abs=0.1) and timeline["scenes"][-1]["end"] == pytest.approx(timeline["duration"], abs=0.01)
    plain = json.loads(standard.audio_provenance.read_text())
    assert plain["delivery"] == "standard" and not plain["sound_effects"] and not plain["sfx_enabled"]


def test_synthesize_honours_the_gaps_it_is_given(monkeypatch):
    from tests.test_kahani_pipeline import FIXTURE, fake_tts
    from tubeforge.media import speech
    monkeypatch.setattr(speech, "configured_chunk_chars", lambda: 100)      # small chunks, so a scene has several lines and the line gap is visible
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    default_voice, default_spans = kahani_short.synthesize(plan, fake_tts, ffmpeg="ffmpeg", cancelled=lambda: False)
    tight_voice, tight_spans = kahani_short.synthesize(plan, fake_tts, ffmpeg="ffmpeg", cancelled=lambda: False, line_gap=0.1, scene_gap=0.25)
    assert len(tight_voice) < len(default_voice) and len(tight_spans) == len(default_spans)
    within = [b.start - a.end for a, b in zip(tight_spans, tight_spans[1:]) if a.scene == b.scene]
    across = [b.start - a.end for a, b in zip(tight_spans, tight_spans[1:]) if a.scene != b.scene]
    assert within and across and all(g == pytest.approx(0.1, abs=0.01) for g in within) and all(g == pytest.approx(0.25, abs=0.01) for g in across)


# --- the QA checks ----------------------------------------------------------------------------------------------------

def _qa():
    spec = importlib.util.spec_from_file_location("qa_check", ROOT / ".agents" / "skills" / "om-video-quality" / "qa_check.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@needs_ffmpeg
def test_qa_measures_the_silence_share_of_a_narration_stem(tmp_path):
    qa = _qa()
    tone = (0.3 * np.sin(2 * np.pi * 200 * np.arange(SR) / SR)).astype(np.float32)
    path = tmp_path / "voice.wav"
    sf.write(path, np.concatenate([tone, np.zeros(SR // 2, np.float32), tone]), SR)
    assert qa.silence_share(path) == pytest.approx(0.5 / 2.5, abs=0.03)
    assert qa.silence_share(tmp_path / "missing.wav") is None


def test_the_qa_pace_ceiling_allows_the_measured_reference_rate():
    assert _qa().WORDS_PER_SECOND[1] >= 3.3 and _qa().REEL_MIN_WORDS_PER_SECOND == 3.0


# --- the writer profile -----------------------------------------------------------------------------------------------

def test_the_kahani_profile_carries_the_measured_reel_style_and_still_satisfies_the_checks_it_names():
    text = (ROOT / ".agents/skills/yt-script/kahani-v1.md").read_text(encoding="utf-8")
    for marker in ("Reel narrator style", "Stakes in the question", "Dialogue as small scenes", "Escalation ladder", "The closing line", "no quotation marks", "never over 20"):
        assert marker in text
    from tubeforge.providers.content.kahani import MAX_SENTENCE_WORDS
    assert MAX_SENTENCE_WORDS == 20 and len(text.encode()) <= 40_000
    assert "docs/reference-audio-analysis.md" in text and (ROOT / "docs" / "reference-audio-analysis.md").is_file()


def test_the_audio_delivery_skill_names_the_real_modules_and_tools():
    skill = (ROOT / ".agents/skills/om-audio-delivery/SKILL.md").read_text(encoding="utf-8")
    assert skill.startswith("---\nname: om-audio-delivery\n")
    for path in ("src/tubeforge/media/speech.py", "src/tubeforge/media/delivery.py", "scripts/audio_profile.py", "scripts/speech_check.py",
                 "docs/reference-audio-analysis.md", "docs/speech-pipeline.md", "docs/master-prompts/kahani-reel-narrator.md"):
        assert path in skill and (ROOT / path).is_file(), path
    assert subprocess.run(["git", "check-ignore", "-q", "docs/reference-audio-analysis.md"], cwd=ROOT).returncode == 1   # the evidence is committed, not ignored
