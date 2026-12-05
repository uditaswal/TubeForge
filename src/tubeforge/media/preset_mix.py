"""Apply an audio preset to a narration and its placed bed (mono float32, before mastering)."""

from __future__ import annotations

import wave
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tubeforge.media import dramatic_cue as dc
from tubeforge.media.audio_presets import SPINE_BED_DB, AudioPreset

SFX_NAMES = ("boom", "whoosh", "bell", "rise", "river", "thud", "swish", "tick")
# Per-cut hit tables (from the proof): scene starts get whoosh before + thud on the cut.
WHOOSH_LEAD_S, WHOOSH_GAIN, THUD_GAIN = 0.18, 0.16, 0.38
ROTATION = (("swish", -0.04, 0.20), ("tick", 0.0, 0.22), ("thud", 0.0, 0.26))
AMBIENCE_GAIN = 0.20
SILENCE_LEAD_S, RISER_LEAD_S = 0.30, 1.2
# Music swells into pauses: gain while speaking is 1, in a pause it is 1 + SWELL_BOOST (proof: 0.45 -> 1.70).
SWELL_BOOST = 1.25 / 0.45
CLIMAX_RAMP_S = 1.5


@dataclass(frozen=True)
class Cut:
    t: float
    scene_start: bool = False


def _db(x: float) -> float:
    return 10 ** (x / 20)


def _rms(x: np.ndarray) -> float:
    return float(np.sqrt(np.mean(np.square(x, dtype=np.float64))) + 1e-12) if len(x) else 1e-12


def load_wav(path: Path, rate: int) -> np.ndarray:
    """Read a PCM wav as mono float32 at ``rate`` (linear resample if needed)."""
    with wave.open(str(path), "rb") as w:
        ch, width, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError(f"{path.name}: only 16-bit PCM wav is supported")
    x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    if sr != rate and len(x):
        t_new = np.arange(int(len(x) * rate / sr)) / rate
        x = np.interp(t_new, np.arange(len(x)) / sr, x).astype(np.float32)
    return x.astype(np.float32)


def _fade(x: np.ndarray, rate: int, a: float, b: float) -> np.ndarray:
    x = x.copy()
    fa, fb = min(int(a * rate), len(x)), min(int(b * rate), len(x))
    if fa:
        x[:fa] *= np.linspace(0, 1, fa, dtype=np.float32)
    if fb:
        x[-fb:] *= np.linspace(1, 0, fb, dtype=np.float32)
    return x


def _place(out: np.ndarray, snd: np.ndarray, t: float, gain: float, rate: int) -> None:
    i = int(round(t * rate))
    if i < 0 or i >= len(out):
        return
    k = min(len(snd), len(out) - i)
    out[i:i + k] += snd[:k] * gain


def _smooth(x: np.ndarray, rate: int, attack: float, release: float) -> np.ndarray:
    ca, cr = np.exp(-1 / (attack * rate)), np.exp(-1 / (release * rate))
    out = np.empty_like(x)
    y = 0.0
    for i, v in enumerate(x.tolist()):
        y = ca * y + (1 - ca) * v if v > y else cr * y + (1 - cr) * v
        out[i] = y
    return out


def speaking_envelope(voice: np.ndarray, rate: int) -> np.ndarray:
    """0..1 per sample: 1 while the narrator speaks, 0 in pauses (thresholds relative to the voice level)."""
    ref = _rms(voice)
    k = max(1, int(0.05 * rate))
    env = np.sqrt(np.convolve(np.square(voice, dtype=np.float64), np.ones(k) / k, mode="same"))
    speaking = np.clip((env - 0.25 * ref) / (0.5 * ref), 0, 1)
    return _smooth(speaking.astype(np.float32), rate, 0.15, 0.45)


def music_gain_curve(preset: AudioPreset, voice: np.ndarray, rate: int, n: int, climax_t: float | None) -> np.ndarray:
    """Per-sample factor applied to the spine-placed bed so it sits at the preset's level under the voice."""
    intimate, climax = (_db(SPINE_BED_DB - d) for d in preset.music_under_voice_db)
    tt = np.arange(n) / rate
    if climax_t is None:
        arc = np.full(n, intimate)
    else:
        arc = np.interp(tt, [0, max(0.0, climax_t - CLIMAX_RAMP_S), climax_t], [intimate, intimate, climax])
    if not preset.swell_into_pauses:
        return arc.astype(np.float32)
    speak = speaking_envelope(voice, rate)[:n]
    return (arc * (1 + SWELL_BOOST * (1 - speak))).astype(np.float32)


def _cue_beats(preset: AudioPreset, scene_starts: list[float], dramatic: Iterable[int]) -> list[dc.TimedBeat]:
    beats: list[dc.TimedBeat] = []
    for s in sorted(dramatic):
        if not 0 <= s < len(scene_starts):
            continue
        t = scene_starts[s]
        if preset.silence_beats and t - SILENCE_LEAD_S >= 0:
            beats.append(dc.TimedBeat(t - SILENCE_LEAD_S, ("dramatic",), "silence_beat", 1.0))
        if preset.cue_layer:
            if t - RISER_LEAD_S >= 0:
                beats.append(dc.TimedBeat(t - RISER_LEAD_S, ("dramatic",), "riser", 0.7))
            beats.append(dc.TimedBeat(t, ("dramatic",), "impact", 1.0))
    return beats


def apply_preset(preset: AudioPreset, *, voice: np.ndarray, placed_bed: np.ndarray, rate: int,
                 scene_starts: list[float], cuts: list[Cut], dramatic_scenes: set[int],
                 sfx_dir: str | Path) -> np.ndarray:
    """Return the mono float32 mix (before mastering). ``standard`` returns ``voice + placed_bed`` unchanged."""
    if preset.is_standard:
        return voice + placed_bed
    n = len(voice)
    sfx_dir = Path(sfx_dir)
    climax_t = None
    if preset.climax_start_scene is not None and preset.climax_start_scene < len(scene_starts):
        climax_t = float(scene_starts[preset.climax_start_scene])
    bed = placed_bed[:n] * music_gain_curve(preset, voice, rate, n, climax_t)[:len(placed_bed[:n])]

    beats = _cue_beats(preset, scene_starts, dramatic_scenes)
    stinger = None
    if preset.cue_layer and preset.brand_sting_path:
        stinger = dc.resolve_brand_stinger({dc.BRAND_STINGER_CONFIG_KEY: preset.brand_sting_path})
    cues = dc.derive_cues(beats, include_brand_stinger=stinger is not None)
    bed = bed * dc.ducking_envelope(cues, len(bed), rate)[:len(bed)]
    out = np.zeros(n, dtype=np.float32)
    out[:len(bed)] += voice[:len(bed)] + bed
    out[len(bed):] += voice[len(bed):]

    cache: dict[str, np.ndarray] = {}

    def sfx(name: str) -> np.ndarray:
        if name not in cache:
            cache[name] = load_wav(sfx_dir / f"{name}.wav", rate)
        return cache[name]

    if preset.ambience:
        end = climax_t if climax_t is not None else n / rate
        amb = sfx(preset.ambience)
        length = int(end * rate)
        if length > 0 and len(amb):
            loop = np.tile(amb, length // len(amb) + 2)[:length]
            _place(out, _fade(loop, rate, 1.0, 2.0), 0.0, AMBIENCE_GAIN, rate)
    if preset.cue_layer:
        last_impact = max((c.time_s for c in cues if c.kind == "impact"), default=None)
        for c in cues:
            if c.kind == "impact":
                if c.time_s == last_impact and len([x for x in cues if x.kind == "impact"]) > 1:
                    _place(out, sfx("bell"), c.time_s, 0.35, rate)
                    _place(out, sfx("boom"), c.time_s, 0.25, rate)
                else:
                    _place(out, sfx("boom"), c.time_s, 0.55 * c.intensity, rate)
            elif c.kind == "riser":
                _place(out, sfx("rise"), c.time_s, 0.45, rate)
        if stinger is not None:
            first = min((c.time_s for c in cues if c.kind == "stinger"), default=None)
            if first is not None:
                _place(out, load_wav(stinger, rate), first, 0.5, rate)
    if preset.sfx_per_cut:
        for i, cut in enumerate(cuts):
            if cut.scene_start:
                _place(out, sfx("whoosh"), cut.t - WHOOSH_LEAD_S, WHOOSH_GAIN, rate)
                _place(out, sfx("thud"), cut.t, THUD_GAIN, rate)
            else:
                name, off, gain = ROTATION[i % 3]
                _place(out, sfx(name), cut.t + off, gain, rate)
    return out
