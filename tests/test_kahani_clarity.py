import json
import shutil

import numpy as np
import pytest
import soundfile as sf

from tubeforge.rendering.kahani import clarity

RATE = 24000


def tone(freq: float, seconds: float, amp: float = 0.4) -> np.ndarray:
    t = np.arange(int(seconds * RATE)) / RATE
    return amp * np.sin(2 * np.pi * freq * t)


def speech_like(seconds: float = 6.0, seed: int = 1) -> np.ndarray:
    """0.5 s noise bursts (band-limited to the speech range) separated by 0.7 s of silence."""
    rng = np.random.default_rng(seed)
    out = np.zeros(int(seconds * RATE))
    step = int(1.2 * RATE)
    for start in range(int(0.2 * RATE), len(out) - int(0.5 * RATE), step):
        burst = rng.standard_normal(int(0.5 * RATE))
        spectrum = np.fft.rfft(burst)
        freqs = np.fft.rfftfreq(len(burst), 1 / RATE)
        spectrum[(freqs < 200) | (freqs > 4000)] = 0
        shaped = np.fft.irfft(spectrum, len(burst))
        out[start:start + len(burst)] = 0.3 * shaped / np.max(np.abs(shaped)) * np.hanning(len(burst))
    return out


def add_reverb(signal: np.ndarray, rt60: float = 0.6, wet: float = 0.8) -> np.ndarray:
    n = int(rt60 * RATE)
    rng = np.random.default_rng(7)
    impulse = rng.standard_normal(n) * np.exp(-6.9 * np.arange(n) / n)
    size = 1 << (len(signal) + n).bit_length()
    tail = np.fft.irfft(np.fft.rfft(signal, size) * np.fft.rfft(impulse, size), size)[: len(signal)]
    tail *= np.max(np.abs(signal)) / max(np.max(np.abs(tail)), 1e-9)
    return signal * (1 - wet * 0.3) + tail * wet


def test_presence_to_mud_rises_with_presence_energy():
    mud = tone(300, 2, 0.4)
    muddy = mud + tone(3000, 2, 0.05)
    clear = mud + tone(3000, 2, 0.4)
    assert clarity.presence_to_mud_db(clear, RATE) > clarity.presence_to_mud_db(muddy, RATE) + 10


def test_reverb_tail_is_higher_with_reverb_than_dry():
    dry = speech_like()
    wet = add_reverb(dry)
    ends = clarity.phrase_ends(clarity.active_frames(dry, RATE))
    assert len(ends) >= 4
    dry_tail = clarity.reverb_tail_db(dry, RATE, ends)
    wet_tail = clarity.reverb_tail_db(wet, RATE, ends)
    assert wet_tail > dry_tail + 10


def test_clipping_metrics_and_thd_move_when_a_tone_is_clipped():
    clean = tone(1000, 1, 0.5)
    clipped = np.clip(tone(1000, 1, 1.6), -1.0, 1.0)
    clean_m, clipped_m = clarity.clipping_metrics(clean), clarity.clipping_metrics(clipped)
    assert clean_m["samples_above_minus_0_5_dbfs"] == 0
    assert clipped_m["samples_above_minus_0_5_dbfs"] > 1000
    assert clipped_m["flat_top_samples"] > clean_m["flat_top_samples"]
    assert clipped_m["crest_factor_db"] < clean_m["crest_factor_db"]
    assert clarity.thd_percent(clean, RATE, 1000) < 1.0
    assert clarity.thd_percent(clipped, RATE, 1000) > 10.0


def test_speech_to_background_follows_the_music_level():
    voice = speech_like()
    rng = np.random.default_rng(3)
    quiet = rng.standard_normal(len(voice)) * 0.01
    loud = quiet * 8
    assert clarity.speech_to_background_db(voice, voice + quiet, RATE) > clarity.speech_to_background_db(voice, voice + loud, RATE) + 10


def test_speech_to_background_does_not_depend_on_the_masters_gain():
    voice = speech_like()
    rng = np.random.default_rng(3)
    background = rng.standard_normal(len(voice)) * 0.01
    same_gain = clarity.speech_to_background_db(voice, voice + background, RATE)
    mastered = clarity.speech_to_background_db(voice, 0.37 * (voice + background), RATE)  # the mix was normalised after the stem was saved
    assert mastered == pytest.approx(same_gain, abs=0.3)
    assert clarity.voice_gain_in_mix(voice, 0.37 * (voice + background), RATE) == pytest.approx(0.37, abs=0.02)


def test_estimate_lag_finds_a_delayed_mix_and_alignment_restores_the_metric():
    voice = speech_like()
    background = np.random.default_rng(3).standard_normal(len(voice)) * 0.01
    delayed = np.concatenate([np.zeros(240), voice + background])[: len(voice)]
    assert clarity.estimate_lag(voice, delayed, RATE) == 240
    assert clarity.estimate_lag(voice, voice + background, RATE) == 0
    aligned = clarity.align_voice(voice, 240)[: len(delayed)]
    assert clarity.speech_to_background_db(aligned, delayed, RATE) == pytest.approx(clarity.speech_to_background_db(voice, voice + background, RATE), abs=1.0)


def test_character_error_rate_ignores_punctuation_and_spaces_and_counts_edits():
    reference = "रानी गरजी, मैं अपनी झाँसी नहीं दूँगी!"
    assert clarity.character_error_rate(reference, "रानी  गरजी मैं अपनी झाँसी नहीं दूँगी") == 0
    assert clarity.character_error_rate(reference, "रानी गरजी मै अपनी झाँसी नहीं दूँगी") > 0
    # decomposed nukta in the hypothesis still matches
    assert clarity.character_error_rate("ज़िंदा", "ज़िंदा") == 0
    with pytest.raises(ValueError):
        clarity.character_error_rate("   ", "x")


def test_script_text_reads_both_script_shapes():
    reel = {"scenes": [{"lines": [{"text": "एक।"}, {"text": "दो।"}]}]}
    plan = {"scenes": [{"narration": "तीन।"}]}
    assert clarity.script_text(reel) == "एक। दो।"
    assert clarity.script_text(plan) == "तीन।"
    with pytest.raises(ValueError):
        clarity.script_text({"scenes": []})


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required for the loudness measurement")
def test_build_report_end_to_end_without_whisper(tmp_path):
    voice = speech_like()
    music = np.random.default_rng(5).standard_normal(len(voice)) * 0.004
    sf.write(tmp_path / "voice.wav", voice, RATE)
    sf.write(tmp_path / "mix.wav", voice + music, RATE)
    script = tmp_path / "script.json"
    script.write_text(json.dumps({"scenes": [{"narration": "रानी गरजी।"}]}), encoding="utf-8")
    report = clarity.build_report(
        tmp_path / "mix.wav", voice_path=tmp_path / "voice.wav", script_path=script, transcribe_mix=False
    )
    assert report["version"] == clarity.REPORT_VERSION
    assert -60 < report["loudness"]["lufs"] < 0
    assert report["speech_to_background_db"] > 15
    assert report["reverb_tail_db"]["phrases"] >= 4
    assert "intelligibility" not in report
    report = clarity.build_report(
        tmp_path / "mix.wav", voice_path=tmp_path / "voice.wav", script_path=script, transcript="रानी गरजी"
    )
    assert report["intelligibility"]["cer"] == 0
