"""Clear-narration mix chain shared by every narrated pipeline (Story clear mode, Kahani, Docu): voice polish, music carve, voice-keyed ducking, two-pass master.

Replaces the foggy chain found in the Rani reel (see docs/kahani-video-plan.md, "What the Rani reel taught us", item 6):
no room reverb on the voice, band-limited (soxr) resampling, no ``tanh`` saturation, a mud/presence EQ on the voice,
music carved out of the 150-500 Hz and 1-4 kHz speech bands, a smooth 11 dB duck with 80 ms attack / 300 ms release and a
true-peak limiter plus two-pass loudness normalisation.

numpy and FFmpeg only (no scipy). Every function is deterministic.
"""
from __future__ import annotations

import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np
import soundfile as sf

from tubeforge.rendering import loudness

# 80 Hz high-pass, -4 dB bell at 250 Hz (mud), +3.5 dB presence at 3 kHz, gentle 2.5:1 compression instead of saturation.
VOICE_POLISH = (
    "highpass=f=80,"
    "equalizer=f=250:t=q:w=1.0:g=-4,"
    "equalizer=f=3000:t=q:w=0.7:g=3.5,"
    "acompressor=threshold=0.125:ratio=2.5:attack=10:release=120:makeup=1.5"
)
# Music is carved where the voice lives: -6 dB around 150-500 Hz, -4 dB around 1-4 kHz.
MUSIC_CARVE = "equalizer=f=300:t=q:w=0.7:g=-6,equalizer=f=2200:t=q:w=0.5:g=-4"

DUCK_DEPTH_DB = 11.0
DUCK_ATTACK_S = 0.08
DUCK_RELEASE_S = 0.30
BED_BELOW_VOICE_DB = 20.0
# FFmpeg alimiter delays its output by its attack (lookahead). Two limiter stages x 5 ms; trimmed so the master stays sample-aligned with the voice.
LIMITER_DELAY_S = 0.010
QA_LUFS = (-15.0, -13.0)
QA_TRUE_PEAK = -1.5
TARGET_LUFS = -14.0
CORRECTION_PEAK = -2.0   # a corrected master keeps the same AAC headroom the first pass aims for (encoding overshoots peaks)


def _run(command: list[str], *, deadline: float, cancelled=None) -> None:
    if cancelled is not None:
        from tubeforge.rendering.shorts.encode import checked
        checked(command, deadline=deadline, cancelled=cancelled)
        return
    remaining = max(5.0, deadline - time.monotonic())
    result = subprocess.run(command, capture_output=True, text=True, timeout=remaining, check=False)
    if result.returncode:
        raise RuntimeError(f"ffmpeg failed: {result.stderr.strip()[-300:]}")


def ffmpeg_filter(samples: np.ndarray, rate: int, af: str, *, out_rate: int | None = None, ffmpeg: str = "ffmpeg",
                  timeout: float = 120.0, cancelled=None) -> np.ndarray:
    """Run a mono float signal through an FFmpeg audio filter chain and return the result as float32."""
    deadline = time.monotonic() + timeout
    with tempfile.TemporaryDirectory() as folder:
        source, target = Path(folder, "in.wav"), Path(folder, "out.wav")
        sf.write(source, samples.astype(np.float32), rate, subtype="FLOAT")
        command = [ffmpeg, "-y", "-v", "error", "-i", str(source), "-af", af]
        if out_rate:
            command += ["-ar", str(out_rate)]
        _run(command + ["-c:a", "pcm_f32le", str(target)], deadline=deadline, cancelled=cancelled)
        data, _ = sf.read(target, dtype="float32", always_2d=False)
    return data


def resample_soxr(samples: np.ndarray, rate_from: int, rate_to: int, *, ffmpeg: str = "ffmpeg", cancelled=None) -> np.ndarray:
    """Band-limited resampling (replaces the reel's linear ``np.interp``, which dulls the highs)."""
    if rate_from == rate_to:
        return samples.astype(np.float32)
    return ffmpeg_filter(samples, rate_from, "aresample=resampler=soxr:precision=28", out_rate=rate_to, ffmpeg=ffmpeg, cancelled=cancelled)


def polish_voice(voice: np.ndarray, rate: int, *, ffmpeg: str = "ffmpeg", cancelled=None) -> np.ndarray:
    """High-pass, de-mud, add presence, gentle compression. No reverb, no saturation."""
    polished = ffmpeg_filter(voice, rate, VOICE_POLISH, ffmpeg=ffmpeg, cancelled=cancelled)
    return polished[: len(voice)] if len(polished) >= len(voice) else np.pad(polished, (0, len(voice) - len(polished)))


def carve_music(music: np.ndarray, rate: int, *, ffmpeg: str = "ffmpeg", cancelled=None) -> np.ndarray:
    """Static carve of the speech bands out of the bed (channel by channel for stereo ``(2, n)``)."""
    if music.ndim == 2:
        return np.stack([carve_music(channel, rate, ffmpeg=ffmpeg, cancelled=cancelled) for channel in music])
    carved = ffmpeg_filter(music, rate, MUSIC_CARVE, ffmpeg=ffmpeg, cancelled=cancelled)
    return carved[: len(music)] if len(carved) >= len(music) else np.pad(carved, (0, len(music) - len(carved)))


def voice_activity(voice: np.ndarray, rate: int, *, control_hz: int = 100, below_peak_db: float = 30.0) -> np.ndarray:
    """Boolean activity at ``control_hz`` (frames of 1/control_hz s), relative to the 95th-percentile level."""
    hop = max(1, rate // control_hz)
    frames = max(1, len(voice) // hop)
    shaped = voice[: frames * hop].reshape(frames, hop)
    level = 10 * np.log10(np.maximum(np.mean(shaped ** 2, axis=1), 1e-12))
    return level > (np.percentile(level, 95) - below_peak_db)


def duck_gain(voice: np.ndarray, rate: int, *, depth_db: float = DUCK_DEPTH_DB, attack_s: float = DUCK_ATTACK_S,
              release_s: float = DUCK_RELEASE_S, control_hz: int = 100, hold_s: float = 0.12) -> np.ndarray:
    """Per-sample linear gain for the bed: ``depth_db`` below unity while the voice speaks, eased with attack/release.

    ``hold_s`` bridges tiny gaps between words so the bed does not pump inside a sentence.
    """
    active = voice_activity(voice, rate, control_hz=control_hz)
    hold = max(1, int(hold_s * control_hz))
    held = np.convolve(active.astype(float), np.ones(hold), mode="full")[: len(active)] > 0
    target = np.where(held, 10 ** (-depth_db / 20), 1.0)
    attack = 1 - np.exp(-1 / (attack_s * control_hz))
    release = 1 - np.exp(-1 / (release_s * control_hz))
    gain = np.empty_like(target)
    current = 1.0
    for i, goal in enumerate(target):
        coefficient = attack if goal < current else release
        current += (goal - current) * coefficient
        gain[i] = current
    times = np.arange(len(gain)) / control_hz
    return np.interp(np.arange(len(voice)) / rate, times, gain).astype(np.float32)


def place_bed(bed: np.ndarray, voice: np.ndarray, rate: int, *, below_voice_db: float = BED_BELOW_VOICE_DB, ffmpeg: str = "ffmpeg", cancelled=None) -> tuple[np.ndarray, dict]:
    """Carve, duck and scale ``bed`` (mono ``(n,)`` or stereo ``(2, n)``) so that during speech it sits ``below_voice_db``
    under the voice (RMS). The result has the same shape as ``bed``."""
    n = len(voice)
    stereo = bed.ndim == 2
    channels = bed[:, :n] if stereo else bed[None, :n]
    # A bed cut to a duration in seconds can land a sample short of the voice.
    if channels.shape[1] < n:
        channels = np.pad(channels, ((0, 0), (0, n - channels.shape[1])))
    carved = np.stack([carve_music(channel, rate, ffmpeg=ffmpeg, cancelled=cancelled) for channel in channels])
    ducked = carved * duck_gain(voice, rate)[None, :]
    active = np.repeat(voice_activity(voice, rate), max(1, rate // 100))[:n]
    if active.size < n:
        active = np.pad(active, (0, n - active.size))
    voice_rms = float(np.sqrt(np.mean(voice[active] ** 2))) if active.any() else float(np.sqrt(np.mean(voice ** 2)))
    mono = ducked.mean(axis=0)
    bed_rms = float(np.sqrt(np.mean(mono[active] ** 2))) if active.any() else float(np.sqrt(np.mean(mono ** 2)))
    scale = voice_rms / max(bed_rms, 1e-9) * 10 ** (-below_voice_db / 20)
    info = {"duck_depth_db": DUCK_DEPTH_DB, "bed_below_voice_db": below_voice_db, "bed_scale": round(scale, 4)}
    placed = (ducked * scale).astype(np.float32)
    return (placed if stereo else placed[0]), info


def master_two_pass(raw: Path, final: Path, *, ffmpeg: str = "ffmpeg", rate: int | None = None, cancelled=None) -> dict:
    """True-peak limiter, then measure and apply a linear two-pass loudnorm; verify inside the QA contract."""
    try:
        seconds = sf.info(str(raw)).duration
    except RuntimeError:
        seconds = 0.0
    # 240 s covers a Short; long form needs time in proportion to its length (about 0.5 s per audio second).
    deadline = time.monotonic() + max(240.0, seconds * 0.5)
    rate = rate or sf.info(str(raw)).samplerate  # loudnorm otherwise upsamples its output to 192 kHz
    limited = final.with_suffix(".limited.wav")
    pending = final.with_suffix(".pending.wav")
    try:
        _run([ffmpeg, "-y", "-v", "error", "-i", str(raw), "-af", "alimiter=limit=0.89:attack=5:release=50:level=disabled",
              "-c:a", "pcm_f32le", str(limited)], deadline=deadline, cancelled=cancelled)
        measured = loudness.analyze(limited, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled, poll_seconds=0.1,
                                    target_i=TARGET_LUFS, target_tp=-2.0, target_lra=11.0)
        graph = (f"loudnorm=I={TARGET_LUFS}:TP=-2.0:LRA=11:measured_I={measured['input_i']}:measured_TP={measured['input_tp']}"
                 f":measured_LRA={measured['input_lra']}:measured_thresh={measured['input_thresh']}"
                 f":offset={measured['target_offset']}:linear=true,alimiter=limit=0.80:level=false,"
                 f"atrim=start={LIMITER_DELAY_S},asetpts=PTS-STARTPTS")
        command = [ffmpeg, "-y", "-v", "error", "-i", str(limited), "-af", graph, "-ar", str(rate)]
        _run(command + ["-c:a", "pcm_s24le", str(pending)], deadline=deadline, cancelled=cancelled)
        result = loudness.analyze(pending, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled, poll_seconds=0.1,
                                  target_i=TARGET_LUFS, target_tp=-2.0, target_lra=11.0)
        lufs, peak = float(result["input_i"]), float(result["input_tp"])
        corrections: list[dict] = []
        original = (lufs, peak, result)
        used = False
        if not _comfortable(lufs, peak):
            # Linear loudnorm cannot raise a peaky mix to the target without breaking the peak ceiling (Story's optional clear mode landed at
            # -15.6 LUFS; a deep male Hindi voice at -14.97, a hair from the -15 edge, which AAC encoding can cross). Correct from the first
            # master with measured gain into a lower true-peak limiter, at most three passes, and keep the candidate nearest the target
            # (the original included). A master that is already comfortably inside the contract never reaches this, so its output is unchanged.
            corrected, best_file = final.with_suffix(".corrected.wav"), final.with_suffix(".best.wav")
            gain, ceiling, best = TARGET_LUFS - lufs, 0.74, None
            try:
                for _ in range(3):
                    _run([ffmpeg, "-y", "-v", "error", "-i", str(pending), "-af",
                          f"volume={gain:.2f}dB,alimiter=limit={ceiling}:attack=5:release=60:level=disabled,"
                          f"atrim=start={LIMITER_DELAY_S / 2},asetpts=PTS-STARTPTS", "-ar", str(rate), "-c:a", "pcm_s24le", str(corrected)],
                         deadline=deadline, cancelled=cancelled)
                    result = loudness.analyze(corrected, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled, poll_seconds=0.1,
                                              target_i=TARGET_LUFS, target_tp=-2.0, target_lra=11.0)
                    lufs, peak = float(result["input_i"]), float(result["input_tp"])
                    corrections.append({"gain_db": round(gain, 2), "ceiling": ceiling, "lufs": lufs, "true_peak": peak})
                    if _inside_contract(lufs, peak) and peak <= CORRECTION_PEAK:
                        distance = abs(lufs - TARGET_LUFS)
                        if best is None or distance < best[0]:
                            best = (distance, lufs, peak, result)
                            corrected.replace(best_file)
                        if _comfortable(lufs, peak):
                            break
                    gain += TARGET_LUFS - lufs
                    if peak > CORRECTION_PEAK:
                        ceiling = round(ceiling - 0.06, 2)
                better_than_original = best is not None and (not _inside_contract(original[0], original[1]) or best[0] < abs(original[0] - TARGET_LUFS))
                if better_than_original:
                    best_file.replace(pending)
                    lufs, peak, result = best[1], best[2], best[3]
                    used = True
                else:
                    lufs, peak, result = original
            finally:
                corrected.unlink(missing_ok=True)
                best_file.unlink(missing_ok=True)
        if not _inside_contract(lufs, peak):
            raise RuntimeError(f"master is outside the QA contract: {lufs:.2f} LUFS, {peak:.2f} dBTP")
        if cancelled is not None and cancelled():
            raise RuntimeError("mastering cancelled before promotion")
        pending.replace(final)
    finally:
        limited.unlink(missing_ok=True)
        pending.unlink(missing_ok=True)
    report = {"input_measurement": measured, "mastered_measurement": result, "mastering": "alimiter then two-pass linear loudnorm"}
    if corrections:
        report["corrections"] = corrections
        if used:
            report["mastering"] = "alimiter, two-pass linear loudnorm, then measured gain into a true-peak limiter"
    return report


def _inside_contract(lufs: float, peak: float) -> bool:
    return QA_LUFS[0] <= lufs <= QA_LUFS[1] and peak <= QA_TRUE_PEAK


COMFORT_LU = 0.5   # distance from the contract edges below which a master is corrected towards the target


def _comfortable(lufs: float, peak: float) -> bool:
    """Inside the contract with room to spare: AAC encoding moves loudness and peak a little, so a master a hair from an edge is not safe."""
    return _inside_contract(lufs, peak) and QA_LUFS[0] + COMFORT_LU <= lufs <= QA_LUFS[1] - COMFORT_LU


def mix_clear(voice: np.ndarray, bed: np.ndarray, effects: np.ndarray | None, rate: int, *, ffmpeg: str = "ffmpeg") -> tuple[np.ndarray, dict]:
    """voice + carved/ducked bed + effects, before mastering. ``voice`` is mono; inputs must share ``rate``."""
    polished = polish_voice(voice, rate, ffmpeg=ffmpeg)
    placed, info = place_bed(bed, polished, rate)
    base = np.stack([polished, polished]) if placed.ndim == 2 else polished
    mix = base + placed
    if effects is not None:
        mix = mix + effects[..., : polished.shape[-1]] * 0.6
    return mix.astype(np.float32), info
