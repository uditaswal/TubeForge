from pathlib import Path
import shutil

import numpy as np
import pytest
import soundfile as sf

from tubeforge.rendering import loudness
from tubeforge.rendering.kahani import clarity, mastering

RATE = 24000
pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg is required")


def noise_band(seconds: float, low: float, high: float, amp: float, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(int(seconds * RATE))
    spectrum = np.fft.rfft(x)
    freqs = np.fft.rfftfreq(len(x), 1 / RATE)
    spectrum[(freqs < low) | (freqs > high)] = 0
    y = np.fft.irfft(spectrum, len(x))
    return amp * y / np.max(np.abs(y))


def voice_with_gaps() -> np.ndarray:
    out = np.zeros(int(6 * RATE))
    for start in (0.5, 3.0):
        burst = noise_band(2.0, 200, 4000, 0.3, int(start * 10))
        out[int(start * RATE):int(start * RATE) + len(burst)] = burst * np.hanning(len(burst)) ** 0.2
    return out


def test_duck_gain_is_eleven_db_under_speech_and_unity_in_pauses_with_easing():
    voice = voice_with_gaps()
    gain = mastering.duck_gain(voice, RATE)
    inside = gain[int(1.5 * RATE)]
    pause = gain[int(5.9 * RATE)]
    assert 20 * np.log10(inside) == pytest.approx(-11.0, abs=0.5)
    assert pause > 0.94  # the 300 ms release has recovered to within 0.5 dB of unity
    # the attack is not instantaneous: 20 ms after speech begins the gain is still well above the floor
    assert gain[int(0.52 * RATE)] > 0.5
    # and the release is slower than the attack
    assert gain[int(2.55 * RATE)] < 0.6


def test_carve_music_cuts_speech_bands_more_than_the_rest():
    music = noise_band(3.0, 100, 8000, 0.3, 1)
    carved = mastering.carve_music(music, RATE)
    mud_before, mud_after = clarity.band_energy(music, RATE, clarity.MUD_BAND), clarity.band_energy(carved, RATE, clarity.MUD_BAND)
    hi_before, hi_after = clarity.band_energy(music, RATE, (5500, 8000)), clarity.band_energy(carved, RATE, (5500, 8000))
    assert 10 * np.log10(mud_before / mud_after) > 3.5
    assert abs(10 * np.log10(hi_before / hi_after)) < 1.0


def test_polish_voice_raises_presence_over_mud():
    voice = noise_band(4.0, 100, 6000, 0.3, 2)
    polished = mastering.polish_voice(voice, RATE)
    assert len(polished) == len(voice)
    assert clarity.presence_to_mud_db(polished, RATE) > clarity.presence_to_mud_db(voice, RATE) + 3


def test_resample_soxr_keeps_length_and_a_high_tone():
    t = np.arange(int(2 * RATE)) / RATE
    tone = 0.4 * np.sin(2 * np.pi * 9000 * t)
    out = mastering.resample_soxr(tone, RATE, 44100)
    assert len(out) == pytest.approx(len(tone) * 44100 / RATE, abs=64)
    ratio = np.sqrt(np.mean(out ** 2)) / np.sqrt(np.mean(tone ** 2))
    assert ratio == pytest.approx(1.0, abs=0.05)  # linear interpolation would lose noticeably more at 9 kHz


def test_place_bed_sits_twenty_db_under_the_voice_during_speech():
    voice = voice_with_gaps()
    bed = noise_band(6.0, 100, 6000, 0.4, 3)
    placed, info = mastering.place_bed(bed, voice, RATE)
    active = np.repeat(mastering.voice_activity(voice, RATE), RATE // 100)[: len(voice)]
    v = np.sqrt(np.mean(voice[active] ** 2))
    b = np.sqrt(np.mean(placed[active] ** 2))
    assert 20 * np.log10(v / b) == pytest.approx(20.0, abs=1.0)
    assert info["duck_depth_db"] == 11.0


def test_place_bed_pads_a_bed_one_sample_short():
    voice = voice_with_gaps()
    bed = noise_band(6.0, 100, 6000, 0.4, 3)[: len(voice) - 1]
    placed, _ = mastering.place_bed(bed, voice, RATE)
    assert len(placed) == len(voice)


def test_master_two_pass_lands_inside_the_qa_contract(tmp_path):
    voice = voice_with_gaps()
    bed = noise_band(6.0, 100, 6000, 0.4, 3)
    mix, _ = mastering.mix_clear(voice, bed, None, RATE)
    raw, final = tmp_path / "raw.wav", tmp_path / "mix.wav"
    sf.write(raw, mix, RATE, subtype="FLOAT")
    result = mastering.master_two_pass(raw, final)
    assert final.exists() and not list(tmp_path.glob("*.pending.wav")) and not list(tmp_path.glob("*.limited.wav"))
    lufs, peak = result["mastered_measurement"]["input_i"], result["mastered_measurement"]["input_tp"]
    assert -15.0 <= lufs <= -13.0 and peak <= -1.5
    mastered, _ = clarity.load_mono(final)
    raw_audio, raw_rate = clarity.load_mono(raw)
    assert abs(clarity.estimate_lag(raw_audio, mastered, RATE)) <= 3  # the limiter lookahead is trimmed: no A/V offset
    measured = loudness.analyze(final, ffmpeg="ffmpeg", deadline=__import__("time").monotonic() + 60, cancelled=None, poll_seconds=0.1)
    assert -15.0 <= measured["input_i"] <= -13.0


def test_two_pass_cancellation_preserves_existing_final(tmp_path, monkeypatch):
    raw = tmp_path / 'raw.wav'
    final = tmp_path / 'final.wav'
    raw.write_bytes(b'input')
    final.write_bytes(b'previous final')
    cancelled = [False]
    calls = []

    def fake_run(command, *, deadline, cancelled=None):
        assert cancelled is not None
        Path(command[-1]).write_bytes(b'temporary audio')

    def fake_analyze(path, **kwargs):
        assert kwargs['cancelled'] is not None
        calls.append(path)
        if len(calls) == 2:
            cancelled[0] = True
        return {'input_i': '-14', 'input_tp': '-2', 'input_lra': '5',
                'input_thresh': '-24', 'target_offset': '0'}

    monkeypatch.setattr(mastering, '_run', fake_run)
    monkeypatch.setattr(mastering.loudness, 'analyze', fake_analyze)
    with pytest.raises(RuntimeError, match='cancelled before promotion'):
        mastering.master_two_pass(raw, final, rate=48_000, cancelled=lambda: cancelled[0])
    assert final.read_bytes() == b'previous final'
    assert not final.with_suffix('.limited.wav').exists()
    assert not final.with_suffix('.pending.wav').exists()


def test_resampling_passes_cancellation_to_filter(monkeypatch):
    from tubeforge.rendering.kahani import mastering
    import numpy as np
    callback = lambda: False
    calls = []
    monkeypatch.setattr(mastering, 'ffmpeg_filter', lambda samples, rate, af, **kwargs: calls.append(kwargs) or samples)
    mastering.resample_soxr(np.zeros(20, dtype=np.float32), 24000, 48000, cancelled=callback)
    assert calls[0]['cancelled'] is callback
