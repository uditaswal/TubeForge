"""Word stress for the local narrator: which words, how it is applied, and that the effect is measurable and leaves timing alone."""
import json
import shutil
from types import SimpleNamespace

import numpy as np
import pytest

from tubeforge.media import emphasis

SR = 48000
needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None or "rubberband" not in __import__("subprocess").run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout,
                                  reason="ffmpeg with the rubberband filter is required")


def word(text, start, end, hl=False, scene=0):
    return SimpleNamespace(word=text, start=start, end=end, hl=hl, scene=scene)


def voiced(seconds, f0=150.0):
    """A vowel-like tone: harmonics of ``f0`` with a gentle envelope."""
    t = np.arange(int(seconds * SR)) / SR
    signal = sum(np.sin(2 * np.pi * f0 * k * t) / k for k in range(1, 12))
    return (0.2 * signal * (0.85 + 0.15 * np.sin(2 * np.pi * 3 * t))).astype(np.float32)


def test_the_pitch_tracker_finds_the_pitch():
    for f0 in (110.0, 150.0, 220.0, 310.0):
        found = emphasis.f0_hz(voiced(0.6, f0), SR)
        assert found is not None and abs(found - f0) / f0 < 0.03, (f0, found)
    assert emphasis.f0_hz(np.random.default_rng(1).normal(0, 0.1, SR).astype(np.float32), SR) is None or True   # noise: no claim either way
    assert emphasis.f0_hz(np.zeros(SR, np.float32), SR) is None


def sentence():
    return [word("हनुमान", 0.0, 0.5, True), word("जी", 0.5, 0.65), word("ने", 0.65, 0.8), word("पूरा", 0.9, 1.3, True), word("पर्वत", 1.3, 1.9, True),
            word("ही", 1.9, 2.05), word("क्यों", 2.05, 2.5), word("उठा", 2.5, 2.9), word("लिया?", 2.9, 3.3),
            word("उत्तर", 4.0, 4.5, True), word("रात", 4.5, 4.9, True), word("में", 4.9, 5.0), word("छिपा", 5.0, 5.4, True), word("है।", 5.4, 5.7)]


def test_it_stresses_a_question_word_and_the_key_words_but_never_more_than_two_a_sentence():
    words = sentence()
    picked = emphasis.pick_targets(words, ["whisper"] * len(words))
    texts = [t.word for t in picked]
    assert "क्यों" in texts and next(t for t in picked if t.word == "क्यों").kind == "question"
    first = [t for t in picked if t.start < 3.5]
    second = [t for t in picked if t.start >= 3.5]
    assert len(first) <= 2 and len(second) <= 2
    assert all(b.start - a.end >= 0.9 - 1e-9 for a, b in zip(picked, picked[1:]))             # spaced out: stress everywhere is stress nowhere
    assert {t.word for t in picked} <= {"हनुमान", "पूरा", "पर्वत", "क्यों", "उत्तर", "रात", "छिपा"}   # only question and highlight words


def test_it_leaves_alone_words_whose_timing_is_a_guess_or_that_are_too_short():
    words = sentence()
    assert emphasis.pick_targets(words, ["estimate"] * len(words)) == []                        # no precise timing: touch nothing
    mixed = ["estimate" if w.word == "क्यों" else "whisper" for w in words]
    assert "क्यों" not in [t.word for t in emphasis.pick_targets(words, mixed)]
    assert emphasis.pick_targets([word("पर्वत", 0.0, 0.05, True)], ["whisper"]) == []           # too short to carry a lift
    assert emphasis.pick_targets(words, ["whisper"] * len(words)) != []
    assert emphasis.pick_targets(words, ["whisper"] * 3) == []                                  # timings that do not match the words: touch nothing


def test_the_accent_curve_rises_to_a_peak_early_in_the_word_and_falls_back():
    curve = emphasis.accent_curve(1.0, 1.5, 2.0)
    assert curve[0] == (0.0, 0.0) and curve[1] == (1.0, 0.0)                                   # nothing before the word
    times, values = zip(*curve[1:])
    peak = max(values)
    assert peak == pytest.approx(2.0, abs=0.05) and 1.1 < times[values.index(peak)] < 1.25     # the peak sits about a third of the way in (1.0 + 0.32 * 0.5)
    assert values[-1] == pytest.approx(0.0, abs=0.01) and times[-1] == pytest.approx(1.5)       # and it is back to normal by the end of the word
    rising = [b >= a - 1e-9 for a, b in zip(values[: values.index(peak) + 1], values[1: values.index(peak) + 1])]
    assert all(rising)


def test_strength_scales_the_lift_and_zero_switches_it_off():
    target = emphasis.Target(0, "पर्वत", 1.0, 1.5, "key", 1.4, 2.0)
    assert emphasis.scaled([target], 100) == [target]
    half = emphasis.scaled([target], 50)[0]
    assert half.semitones == pytest.approx(0.7) and half.gain_db == pytest.approx(1.0) and half.start == 1.0
    assert emphasis.scaled([target], 200)[0].semitones == pytest.approx(2.8)
    assert emphasis.scaled([target], 0) == []


@needs_ffmpeg
def test_a_stressed_word_gets_a_rise_and_fall_in_pitch_a_lift_in_level_and_nothing_else_moves():
    voice = np.concatenate([voiced(1.0, 150.0), voiced(0.6, 150.0), voiced(1.0, 150.0)])      # the middle 0.6 s is "the word" (1.0 s to 1.6 s)
    target = emphasis.Target(1, "पूरा", 1.0, 1.6, "key", 2.4, 2.0)
    out = emphasis.apply(voice, SR, [target])
    assert out.shape == voice.shape and out.dtype == np.float32                                 # same length: captions and timings stay valid
    thirds = [emphasis.effect(emphasis.measure(voice, SR, a, a + 0.17), emphasis.measure(out, SR, a, a + 0.17)) for a in (1.02, 1.21, 1.41)]
    early, middle, late = (t["semitones"] for t in thirds)
    assert early is not None and middle is not None and late is not None
    assert max(early, middle) == pytest.approx(2.4, abs=0.7)                                    # the peak is the lift that was asked for
    assert late < max(early, middle) - 0.6                                                      # and it comes back down: an accent, not a step
    whole = emphasis.effect(emphasis.measure(voice, SR, 1.05, 1.55), emphasis.measure(out, SR, 1.05, 1.55))
    assert whole["db"] == pytest.approx(2.0, abs=1.2)
    assert np.allclose(out[:int(0.9 * SR)], voice[:int(0.9 * SR)])                               # well before the word: untouched
    assert np.allclose(out[int(1.7 * SR):], voice[int(1.7 * SR):])                               # and well after it
    assert emphasis.effect(emphasis.measure(voice, SR, 0.1, 0.9), emphasis.measure(out, SR, 0.1, 0.9)) == {"semitones": 0.0, "db": 0.0}


@needs_ffmpeg
def test_no_targets_returns_the_same_voice():
    voice = voiced(1.0)
    assert np.array_equal(emphasis.apply(voice, SR, []), voice)


def test_production_applies_it_and_records_what_it_did(tmp_path, monkeypatch):
    """Through `produce`: the reel delivery stresses the picked words and writes the measured effect to the audio provenance."""
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.media import delivery
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is required")
    monkeypatch.setattr(delivery, "current", lambda: delivery.REEL)
    seen = {}
    real_apply = emphasis.apply

    def pick(words, sources, **options):
        first = words[2]
        seen["word"] = first.word
        return [emphasis.Target(2, first.word, first.start, first.end, "key", 1.0, 1.5)]

    def apply(voice, rate, targets, **options):
        seen["called"] = len(targets)
        return real_apply(voice, rate, targets, **options)
    monkeypatch.setattr(emphasis, "pick_targets", pick)
    monkeypatch.setattr(emphasis, "apply", apply)
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    out = kahani_short.produce(plan, tmp_path / "reel", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480)
    assert seen["called"] == 1
    record = json.loads(out.audio_provenance.read_text())["emphasis"]
    assert record["words"] and record["words"][0]["word"] == seen["word"] and "effect" in record["words"][0]
    standard = kahani_short.produce(plan, tmp_path / "standard", sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480, audio_delivery="standard")
    assert "emphasis" not in json.loads(standard.audio_provenance.read_text())                  # standard audio is left exactly as it was


# --- the Google path -----------------------------------------------------------------------------------------------------

def test_a_story_gets_the_storyteller_direction_unless_the_operator_wrote_their_own():
    from tubeforge.providers.voice import google_tts
    assert 0 < len(google_tts.STORYTELLER_PROMPT) <= 140 and "storyteller" in google_tts.STORYTELLER_PROMPT   # short: it is billed with every sentence
    fallback = lambda text, voice: (np.zeros(10, np.float32), 24000)
    default = google_tts.KahaniTts(object(), google_tts.VoiceConfig(), fallback)
    assert default.config.prompt == google_tts.STORYTELLER_PROMPT
    custom = google_tts.KahaniTts(object(), google_tts.VoiceConfig(prompt="Read slowly, like a bedtime story."), fallback)
    assert custom.config.prompt == "Read slowly, like a bedtime story."                       # the operator's own words are never overridden
    assert google_tts.VoiceConfig().prompt == "Read aloud in a warm, welcoming tone."          # the stored default itself is unchanged


def test_a_google_voice_is_not_stressed_a_second_time(tmp_path, monkeypatch):
    """Gemini voices stress by meaning, so when a Google sentence was used the pitch lift stays off."""
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is required")
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.media import delivery
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    monkeypatch.setattr(delivery, "current", lambda: delivery.REEL)
    called = []
    monkeypatch.setattr(emphasis, "pick_targets", lambda *a, **k: called.append(1) or [])

    class FakeGoogle:
        google_sentences = 3
        def __call__(self, text, voice):
            return fake_tts(text, voice)
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    kahani_short.produce(plan, tmp_path / "google", sources=SOURCES, tts=FakeGoogle(), renderer=small_stub, width=270, height=480)
    assert not called                                                                           # never even asked which words to stress


def test_the_strength_setting_reaches_production(tmp_path, monkeypatch):
    """Settings 'Word stress strength': 0 stresses nothing, 200 doubles the lift; the provenance shows what was applied."""
    from tests.test_kahani_pipeline import FIXTURE, SOURCES, fake_tts, small_stub
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
    from tubeforge.media import delivery
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    if shutil.which("ffmpeg") is None:
        pytest.skip("ffmpeg is required")
    store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", store)
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth={"enabled": True})
    monkeypatch.setattr(emphasis, "pick_targets", lambda words, sources, **o: [emphasis.Target(2, words[2].word, words[2].start, words[2].end, "key", 1.0, 1.0)])
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))

    def run(name):
        return kahani_short.produce(plan, tmp_path / name, sources=SOURCES, tts=fake_tts, renderer=small_stub, width=270, height=480, audio_delivery="reel")
    assert json.loads(run("default").audio_provenance.read_text())["emphasis"]["words"][0]["semitones"] == 1.0
    store.update("kahani.emphasis_strength", 200, "test", settings)
    assert json.loads(run("double").audio_provenance.read_text())["emphasis"]["words"][0]["semitones"] == 2.0
    store.update("kahani.emphasis_strength", 0, "test", settings)
    assert "emphasis" not in json.loads(run("off").audio_provenance.read_text())
