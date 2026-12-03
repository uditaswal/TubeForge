"""One speech path (docs/speech-pipeline.md): text cleaning and spoken form, chunking, the Speaker, and its use by Kahani, Docu and Story."""
import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from tubeforge.media import speech, speech_text

FIXTURE = Path(__file__).parent / "fixtures" / "scripts" / "kahani_good.json"


def tone(seconds: float, rate: int = 24_000, level: float = 0.3) -> np.ndarray:
    t = np.arange(int(seconds * rate)) / rate
    return (level * np.sin(2 * np.pi * 180 * t)).astype(np.float32)


def fake_tts(calls):
    def speak(text, voice):
        calls.append((text, voice))
        return np.concatenate([np.zeros(2400, np.float32), tone(0.2 + 0.05 * len(text.split())), np.zeros(2400, np.float32)]), 24_000
    return speak


# --- cleaning and spoken form ---------------------------------------------------------------------------------------

def test_clean_strips_what_the_voice_would_read_aloud_or_ignore():
    text = "**Bold** `code` <break time='1s'/> [a link](https://x.org) 😀 -- done… ok"
    assert speech_text.clean(text) == "Bold code a link— done... ok"
    assert speech_text.clean("# Title\n- item one\n- item two") == "Title item one item two"
    assert speech_text.clean("Attention — Platform 4") == "Attention— Platform 4"


def test_hindi_keeps_its_words_exactly():
    text = "नमस्ते   दुनिया! <b>यह</b> 2026 है।"
    assert speech_text.clean(text, "hi") == "नमस्ते दुनिया! <b>यह</b> 2026 है।"          # words, digits and tags untouched: captions are built from them
    assert speech_text.prepare(text, "hi") == speech_text.clean(text, "hi")


@pytest.mark.parametrize("written,spoken", [
    ("at 10:30 AM", "at ten thirty eh em"),
    ("at 14:05", "at fourteen oh five"),
    ("at 10:00", "at ten o'clock"),
    ("call 555-0194 now", "call five five five, zero one nine four now"),
    ("Error 503 on the server", "Error five zero three on the server"),
    ("we shipped 1,200 units", "we shipped one thousand two hundred units"),
    ("it cost $45000", "it cost forty five thousand dollars"),
    ("in 2026", "in twenty twenty six"),
    ("an API call", "an eh pee eye call"),
    ("version 2.15.0", "version two point fifteen point zero"),
])
def test_english_spoken_form(written, spoken):
    assert speech_text.prepare(written, "en") == spoken


def test_spoken_form_is_idempotent_and_keeps_every_display_word_mapped():
    from tubeforge.rendering.shorts.spoken import prepare_spoken
    once = speech_text.prepare("Error 503 at 10:30 AM, call 555-0194.", "en")
    assert speech_text.prepare(once, "en") == once
    scene = prepare_spoken("Error 503 at 10:30 AM, call 555-0194.", profile="spoken-v1", lexicon={})
    assert len(scene.display_spans) == len("Error 503 at 10:30 AM, call 555-0194.".split())      # one span per display word, captions can collapse back to them
    assert scene.display_spans[0][0] == 0 and all(a[1] == b[0] for a, b in zip(scene.display_spans, scene.display_spans[1:]))


def test_a_number_is_only_read_as_digits_after_an_error_word():
    assert speech_text.prepare("room 503", "en") == "room five hundred three"
    assert speech_text.prepare("HTTP 404", "en").endswith("four zero four")


# --- chunking ---------------------------------------------------------------------------------------------------------

LONG = ("This sentence is rather long and keeps going, with clauses; and more words — until it passes the limit easily. " * 4).strip()


@pytest.mark.parametrize("text", [
    "One. Two. Three.",
    "Short one. Another short one here. " + LONG,
    LONG,
    "Why? Because state is hard. Caches lie. Always. " * 6,
    "पहला वाक्य। दूसरा वाक्य यहाँ है। तीसरा! चौथा? " * 8,
    "A very long unbroken run " + "word " * 120,
])
def test_chunks_never_change_or_drop_a_word_and_respect_the_limit(text):
    pieces = speech_text.chunks(text, 200)
    assert " ".join(pieces) == " ".join(text.split())
    assert all(len(piece) <= 200 for piece in pieces)
    assert all(len(piece) >= speech_text.MIN_CHUNK_CHARS for piece in pieces[:-1]) or len(pieces) == 1


def test_short_sentences_join_and_a_fragment_never_stands_alone():
    pieces = speech_text.chunks("Why? Because state is hard. Caches lie. Always.", 400)
    assert pieces == ["Why? Because state is hard. Caches lie. Always."]
    pieces = speech_text.chunks(LONG + " Ok.", 200)
    assert not pieces[-1].strip() == "Ok."            # the tail is merged or split sensibly, never a two-letter chunk by itself
    assert speech_text.chunks("   ") == [] and speech_text.chunks("") == []
    with pytest.raises(ValueError):
        speech_text.chunks("x", 10)


def test_an_ellipsis_is_not_a_sentence_end():
    assert speech_text.chunks("Wait... what happened here. Then the lights went out all over town.", 400)[0].startswith("Wait... what")
    assert len(speech_text.chunks("Wait... what happened here. Then the lights went out all over town.", 400)) == 1


# --- the Speaker ------------------------------------------------------------------------------------------------------

def make_speaker(calls, **kw):
    return speech.Speaker(fake_tts(calls), rate=24_000, resample=lambda x, a, b: x, chunk_chars=kw.pop("chunk_chars", 400), **kw)


def test_speaker_prepares_chunks_trims_and_keeps_the_text():
    calls = []
    clips = make_speaker(calls).say("Call 555-0194 at 10:30 AM. " + "Another sentence follows here for length. " * 12, "af_bella")
    assert calls[0][0].startswith("Call five five five, zero one nine four at ten thirty eh em.")
    assert all(voice == "af_bella" for _, voice in calls) and len(clips) == len(calls) > 1
    assert all(len(c.text) <= 400 for c in clips)
    assert all(abs(c.samples[0]) < 0.05 and abs(c.samples[-1]) < 0.05 for c in clips)          # silence trimmed (to the lead and tail margins)
    assert clips[0].seconds == pytest.approx(len(clips[0].samples) / 24_000)


def test_speaker_can_skip_preparation_for_text_that_is_already_spoken():
    calls = []
    make_speaker(calls).say("at 10:30 AM", "af_bella", prepare=False)
    assert calls == [("at 10:30 AM", "af_bella")]


def test_speaker_refuses_silence_nonfinite_audio_and_honours_cancellation():
    with pytest.raises(speech.SpeechError, match="almost no audio"):
        speech.Speaker(lambda t, v: (np.zeros(24_000, np.float32), 24_000), rate=24_000, resample=lambda x, a, b: x, chunk_chars=400).say("hello there", "v")
    with pytest.raises(speech.SpeechError, match="almost no audio"):
        speech.Speaker(lambda t, v: (tone(0.05), 24_000), rate=24_000, resample=lambda x, a, b: x, chunk_chars=400).say("hello there", "v")
    with pytest.raises(speech.SpeechError, match="non-finite"):
        speech.Speaker(lambda t, v: (np.full(24_000, np.nan, np.float32), 24_000), rate=24_000, resample=lambda x, a, b: x, chunk_chars=400).say("hello there", "v")
    class Stop(Exception):
        pass
    with pytest.raises(Stop):
        make_speaker([], cancelled=lambda: True, cancel_error=Stop).say("hello there", "v")


def test_speaker_resamples_only_when_the_voice_rate_differs():
    seen = []
    speaker = speech.Speaker(lambda t, v: (tone(0.5, 24_000), 24_000), rate=48_000, resample=lambda x, a, b: (seen.append((a, b)), np.repeat(x, 2))[1], chunk_chars=400)
    clip = speaker.say("hello there", "v")[0]
    assert seen == [(24_000, 48_000)] and clip.seconds == pytest.approx(0.5, abs=0.02)


def test_say_joined_puts_the_gap_between_chunks_only():
    calls = []
    speaker = make_speaker(calls, chunk_chars=200)
    text = "This is the first sentence of the test script and it runs a little long. " * 5
    clips, joined = speaker.say(text, "v"), speaker.say_joined(text, "v", gap=0.5)
    assert len(clips) > 1
    assert len(joined) == sum(len(c.samples) for c in clips) + 0.5 * 24_000 * (len(clips) - 1)


# --- the Settings override reaches the code ---------------------------------------------------------------------------

def test_the_chunk_setting_reaches_every_speaker_and_stays_in_range(tmp_path, monkeypatch):
    from tubeforge.core import runtime_settings as rs
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    store = rs.RuntimeSettings(tmp_path / "runtime-settings.json")
    monkeypatch.setattr(rs, "_shared", store)
    settings = Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))
    assert speech.configured_chunk_chars() == 400 and speech.Speaker(lambda t, v: (tone(1), 24_000), rate=24_000, resample=lambda x, a, b: x).chunk_chars == 400
    store.update("speech.chunk_chars", 250, "test", settings)
    assert speech.configured_chunk_chars() == 250 and speech.Speaker(lambda t, v: (tone(1), 24_000), rate=24_000, resample=lambda x, a, b: x).chunk_chars == 250
    for bad in (100, 900, "300", True):
        with pytest.raises(rs.SettingError):
            store.update("speech.chunk_chars", bad, "test", settings)


# --- the pipelines use it ---------------------------------------------------------------------------------------------

def test_kahani_speaks_through_the_shared_path_and_joins_short_sentences_inside_a_scene():
    from tubeforge.pipeline import kahani_short
    from tubeforge.rendering.kahani.schema import KahaniPlan
    plan = KahaniPlan.model_validate(json.loads(FIXTURE.read_text(encoding="utf-8")))
    calls = []
    voice, spans = kahani_short.synthesize(plan, fake_tts(calls), ffmpeg="ffmpeg", cancelled=lambda: False)
    from tubeforge.providers.content import kahani as writer
    per_sentence = sum(len(writer.sentences(scene.narration)) for scene in plan.scenes)
    assert len(spans) == len(calls) <= per_sentence and spans
    assert {scene for scene in (s.scene for s in spans)} == set(range(len(plan.scenes)))               # a chunk never crosses a scene
    assert all(text == speech_text.prepare(text, "hi") for text, _ in calls)                           # Hindi words reach the voice unchanged
    assert " ".join(span.text for span in spans).split() == " ".join(s.narration for s in plan.scenes).split()


def test_docu_speaks_through_the_shared_path_and_skips_the_spoken_form_when_captions_are_on():
    from tubeforge.docu import run
    plan = SimpleNamespace(language="en", voice="af_bella", scenes=[SimpleNamespace(id="s1", narration="We met at 10:30 AM. The API failed.")])
    spoken, written = [], []
    run.synthesize_scenes(plan, fake_tts(spoken), lambda x, a, b: np.repeat(x, 2))
    run.synthesize_scenes(plan, fake_tts(written), lambda x, a, b: np.repeat(x, 2), prepare=False)
    assert spoken[0][0] == "We met at ten thirty eh em. The eh pee eye failed."
    assert written[0][0] == "We met at 10:30 AM. The API failed."


def test_story_group_is_one_call_when_short_and_chunked_when_long():
    calls = []

    def speak(text, scale=1.0, *, tight=False):
        calls.append((text, tight))
        return tone(0.4), 24_000, "outcome", ("note" if len(calls) == 2 else None)

    audio, rate, outcome, note = speech.speak_plain("Short scene one stays whole. Short scene two joins it.", speak, chunk_chars=400)
    assert calls == [("Short scene one stays whole. Short scene two joins it.", False)] and len(audio) == len(tone(0.4)) and note is None
    calls.clear()
    long_text = " ".join(f"Sentence number {i} says something fairly long about the topic." for i in range(12))
    audio, rate, outcome, note = speech.speak_plain(long_text, speak, chunk_chars=200)
    assert len(calls) > 1 and all(tight for _, tight in calls) and " ".join(text for text, _ in calls) == long_text
    assert len(audio) == len(calls) * len(tone(0.4)) + round(0.12 * 24_000) * (len(calls) - 1) and note == "note" and outcome == "outcome"


def test_studio_voice_preview_hears_the_prepared_text():
    source = (Path(__file__).resolve().parents[1] / "src" / "tubeforge" / "api" / "app.py").read_text()
    import re
    # English and Hindi preview text both go through the one text preparation step
    assert re.search(r"speech_text\.prepare\(.*voice_preview_text", source) and "hindi_preview_text" in source


def test_the_registry_names_the_one_speech_path():
    from tubeforge.pipeline import registry
    assert "media.speech" in registry.VOICE_PATH and set(registry.summary()["shared_stages"]["voice"]) >= {"story", "kahani", "docu"}
