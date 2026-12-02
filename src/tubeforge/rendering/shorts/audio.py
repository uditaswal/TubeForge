"""Reference music algorithm, speech ducking and measured two-pass mastering."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import time

import numpy as np
import soundfile as sf

from tubeforge.rendering.loudness import analyze
from . import sfx
from . import audio_health
from .audio_health import scan_wav
from .encode import checked, file_hash
from .schema import REFERENCE_SHORT_MAX_SECONDS, REFERENCE_SHORT_MIN_SECONDS

SR = 48000

# Four distinct chord-progression/tempo/density moods so every topic does not share the
# identical bed (video-quality review §1, §4.5: "the same four-chord sine pad... under
# every video"). Chosen deterministically from the topic title so a render is reproducible.
# Each entry: (name, bpm, plucks_per_bar, ((root_midi, (triad_midis...)), ...) four bars).
MOODS = (
    ("steady", 96, 8, ((57, (57, 60, 64)), (53, (53, 57, 60)), (48, (48, 52, 55)), (55, (55, 59, 62)))),
    ("driving", 112, 8, ((52, (52, 55, 59)), (48, (48, 52, 55)), (55, (55, 59, 62)), (50, (50, 54, 57)))),
    ("moody", 84, 4, ((50, (50, 53, 57)), (46, (46, 50, 53)), (53, (53, 57, 60)), (48, (48, 52, 55)))),
    ("bright", 104, 8, ((48, (48, 52, 55)), (55, (55, 59, 62)), (57, (57, 60, 64)), (53, (53, 57, 60)))),
)


def mood_for(title: str) -> tuple[str, int, int, tuple]:
    """Deterministic mood pick from the topic title — reproducible, not random per render."""
    digest = hashlib.sha256(title.encode()).hexdigest()
    return MOODS[int(digest[:8], 16) % len(MOODS)]


def _reel_bed_enabled() -> bool:
    """The operator's Settings choice, read when a Short is produced (``story.reel_bed``, off by default)."""
    from tubeforge.core import runtime_settings

    return bool(runtime_settings.shared().value("story.reel_bed", False))


def synth_music(count: int, title: str) -> tuple[np.ndarray, dict]:
    """Original reference pad/bass/plucks; no external sampled recording.

    One of four moods (progression, tempo, pluck density) is picked deterministically from
    the topic title, so videos on different topics no longer share one identical bed.
    """
    name, bpm, plucks_per_bar, progression = mood_for(title)
    music = np.zeros(count, np.float32)
    beat, bar = 60 / bpm, 4 * 60 / bpm
    hz = lambda midi: 440 * 2 ** ((midi - 69) / 12)
    for index, start_seconds in enumerate(np.arange(0, count / SR, bar)):
        start = round(start_seconds * SR)
        n = min(round(bar * SR), count - start)
        t = np.arange(n, dtype=np.float32) / SR
        root, notes = progression[index % len(progression)]
        envelope = np.minimum(t / .4, 1) * np.clip((bar - t) / .5, 0, 1)
        pad = sum(np.sin(2 * np.pi * hz(note + 12) * t) +
                  .4 * np.sin(2 * np.pi * hz(note + 12) * 2.003 * t) for note in notes) / 3
        bass = np.sin(2 * np.pi * hz(root - 12) * t) * .9
        music[start:start + n] += ((pad + bass) * .25 * envelope).astype(np.float32)
        for pluck in range(plucks_per_bar):
            offset = start + round(pluck * beat * SR * 4 / plucks_per_bar)
            length = min(round(.35 * SR), count - offset)
            if length > 0:
                x = np.arange(length, dtype=np.float32) / SR
                music[offset:offset + length] += (np.sin(2 * np.pi * hz(notes[pluck % 3] + 12) * x) *
                                                 np.exp(-9 * x) * .28).astype(np.float32)
    seconds = np.arange(count, dtype=np.float32) / SR
    music *= np.minimum(seconds, 1) * np.minimum((count / SR - seconds) / 1.2, 1)
    normalized = music * (.12 / max(float(np.max(np.abs(music))), 1e-6))
    return normalized, {"mode": "synthesized", "mood": name, "bpm": bpm, "plucks_per_bar": plucks_per_bar,
                        "progression_roots": [root for root, _ in progression]}


def load_track_bed(path: Path, count: int, *, ffmpeg: str, deadline: float, cancelled) -> np.ndarray:
    """Decode a real catalog track to mono float32 at ``SR``, looped or trimmed to ``count``
    samples, with a 0.4 s fade-in and a 1.5 s fade-out (library-loop practice, video-quality
    review §4.5), peak-matched to the synthesized bed's own target so ducking and the final
    loudness gate behave the same regardless of which bed is playing.

    A track shorter than the render is tiled without a crossfade at the internal seam(s) —
    fine for a real song (always longer than a 25–90 s Short); a short looped clip may click
    at the seam, a known simplification.
    """
    raw = checked([ffmpeg, "-y", "-v", "error", "-i", str(path), "-ar", str(SR), "-ac", "1",
                   "-f", "f32le", "-"], deadline=deadline, cancelled=cancelled)
    track = np.frombuffer(raw, dtype=np.float32).copy()
    peak = float(np.max(np.abs(track))) if track.size else 0.0
    if peak < 1e-6:
        raise ValueError("music track decoded to silence")
    track = track / peak
    bed = track[:count].copy() if len(track) >= count else np.tile(track, -(-count // len(track)))[:count]
    fade_in, fade_out = min(round(.4 * SR), count), min(round(1.5 * SR), count)
    if fade_in:
        bed[:fade_in] *= np.linspace(0, 1, fade_in, dtype=np.float32)
    if fade_out:
        bed[-fade_out:] *= np.linspace(1, 0, fade_out, dtype=np.float32)
    return bed * .12  # match synth_music's pre-duck peak


def master(narration: Path, scene_starts: tuple[float, ...], output: Path, *,
           templates: tuple[str, ...], title: str, bed: "Path | str | None" = "synthesized",
           sfx_enabled: bool = True, sfx_max_per_minute: int = 4, sfx_min_gap_s: float = 6.0,
           sfx_peak: float = .18, reveal_times: tuple[float, ...] | None = None,
           packet_times: tuple[tuple[float, ...], ...] | None = None,
           cancelled=lambda: False, ffmpeg="ffmpeg", clear_narration: bool = False,
           clear_voice: bool | None = None, clear_music: bool | None = None,
           clear_mastering: bool | None = None):
    """Mix locally, retain separate stems, then leave AAC true-peak headroom.

    ``templates`` names each scene's template (same order/length as ``scene_starts``);
    ``title`` seeds the music mood.

    ``bed`` selects the music: the string ``"synthesized"`` (default — the mood-varied
    generator, picked deterministically from ``title``), ``None`` for real silence (no music
    track at all), or a ``Path`` to a real, operator-approved catalog file. Before this, every
    render got the synthesized bed unconditionally, regardless of what the operator selected
    (video-quality review §4.5 finding, 26 Oct) — the default here preserves that exact
    behavior for any caller that does not pass ``bed``, so nothing already in flight changes;
    only an explicit choice does.

    ``clear_narration`` opts into the Kahani voice EQ, music carve and two-pass master.
    The default retains the existing reference-Shorts chain. Individual ``clear_voice``,
    ``clear_music`` and ``clear_mastering`` overrides permit controlled A/B comparisons.

    ``sfx_enabled`` retains the explicit off switch. When enabled, the budget scheduler
    chooses a few caused cues; ``reveal_times`` aligns number/typed cues to actual words;
    ``packet_times`` (one tuple per scene, empty where there is no diagram) adds a quiet
    whoosh synced to each attack-diagram connector's travelling packet.
    """
    voice_enabled = clear_narration if clear_voice is None else clear_voice
    music_enabled = clear_narration if clear_music is None else clear_music
    master_enabled = clear_narration if clear_mastering is None else clear_mastering
    if voice_enabled or music_enabled or master_enabled:
        from tubeforge.media import mastering as clear_master
    if len(templates) != len(scene_starts):
        raise ValueError("templates must name every scene (one per scene_starts entry)")
    voice, sample_rate = sf.read(narration, dtype="float32")
    if sample_rate != SR or voice.ndim != 1 or not REFERENCE_SHORT_MIN_SECONDS <= len(voice) / SR <= REFERENCE_SHORT_MAX_SECONDS or not np.isfinite(voice).all():
        raise ValueError(f"mastering requires finite mono 48 kHz narration, {REFERENCE_SHORT_MIN_SECONDS}–{REFERENCE_SHORT_MAX_SECONDS} seconds")
    peak = float(np.max(np.abs(voice)))
    if peak < .001:
        raise ValueError("cannot master silent narration")
    output.mkdir(parents=True, exist_ok=True)
    if voice_enabled:
        if cancelled():
            raise RuntimeError("mastering cancelled before voice processing")
        voice = clear_master.polish_voice(voice, SR, ffmpeg=ffmpeg, cancelled=cancelled)
        if not np.isfinite(voice).all():
            raise ValueError("voice processing produced non-finite audio")
        peak = float(np.max(np.abs(voice)))
        if peak < .001:
            raise ValueError("voice processing produced silence")
    voice = voice * (.75 / peak)
    if voice_enabled or music_enabled or master_enabled:
        sf.write(output / "voice.wav", voice, SR, subtype="FLOAT")
    n = len(voice)
    deadline = time.monotonic() + 240
    if bed == "synthesized" and _reel_bed_enabled():
        from tubeforge.media import delivery
        bed_audio, music_provenance = delivery.drone_bed(n, SR), {"mode": "synthesized", "bed": "reel-drone", "setting": "story.reel_bed"}
    elif bed == "synthesized":
        bed_audio, music_provenance = synth_music(n, title)
    elif bed is None:
        bed_audio, music_provenance = np.zeros(n, np.float32), {"mode": "silence"}
    else:
        bed_audio = load_track_bed(bed, n, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled)
        music_provenance = {"mode": "track", "source_path": str(bed), "source_sha256": file_hash(bed)}
    bed = bed_audio  # from here on, `bed` is the audio array, matching the pre-existing name
    effects = np.zeros(n, np.float32)
    if music_enabled:
        if cancelled():
            raise RuntimeError("mastering cancelled before music processing")
        bed, clear_bed_info = clear_master.place_bed(bed, voice, SR, ffmpeg=ffmpeg, cancelled=cancelled)
    else:
        levels = np.array([np.sqrt(np.mean(voice[i:i + 480] ** 2)) for i in range(0, n, 480)])
        smooth = np.convolve(levels, np.ones(15) / 15, mode="same")
        duck = np.interp(np.arange(n) / 480, np.arange(len(smooth)), 1 - .75 * np.clip(smooth / .08, 0, 1))
        bed *= duck
    mix_health = audio_health.music_under_speech(voice, bed, SR)
    cues_placed, cues_dropped = [], []
    if sfx_enabled:
        cues_placed, cues_dropped = sfx.schedule(scene_starts, templates, n / SR,
                                                  reveal_times=reveal_times,
                                                  packet_times=packet_times,
                                                  max_per_minute=sfx_max_per_minute,
                                                  min_gap_s=sfx_min_gap_s)
        for event in cues_placed:
            cue_name, at = event["cue"], event["at_seconds"]
            cue = sfx.load(cue_name, SR, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled)
            start = round((at - (len(cue) / SR if cue_name == sfx.RISER_CUE else .035)) * SR)
            sfx.place(effects, cue, start, peak=sfx_peak)
    if music_enabled and cues_placed:
        effects *= clear_master.duck_gain(voice, SR)
    sfx_peak_measured = float(np.max(np.abs(effects))) if cues_placed else 0.0
    mix = voice + bed + effects
    if not np.isfinite(mix).all():
        raise ValueError("mastering produced non-finite audio")
    for name, samples in (("music-ducked", bed), ("effects", effects), ("mix-raw", mix)):
        sf.write(output / f"{name}.wav", samples, SR, subtype="FLOAT")
    raw = output / "mix-raw.wav"
    # Speech peaks cap plain linear loudnorm near -16 LUFS. Match loudness with a
    # true-peak limiter in the chain: measure, apply gain+limiter, re-measure and
    # correct (at most three passes), so -14 LUFS holds under the -2.5 dBTP ceiling.
    final = output / "mix.wav"
    if master_enabled:
        if cancelled():
            raise RuntimeError("mastering cancelled before loudness processing")
        temporary = output / "mix.clear-pending.wav"
        try:
            report = clear_master.master_two_pass(raw, temporary, ffmpeg=ffmpeg, rate=SR, cancelled=cancelled)
            if cancelled():
                raise RuntimeError("mastering cancelled before promotion")
            temporary.replace(final)
        finally:
            temporary.unlink(missing_ok=True)
        measured, result = report["input_measurement"], report["mastered_measurement"]
    else:
        measured = analyze(raw, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled, poll_seconds=.1,
                           target_i=-14, target_tp=-2.5, target_lra=9)
        gain = -14 - float(measured["input_i"])
        final = output / "mix.wav"
        temporary = output / "mix.pending.wav"
        result = measured
        try:
            for attempt in range(3):
                checked([ffmpeg, "-y", "-v", "error", "-i", str(raw), "-af",
                         f"volume={gain:.2f}dB,alimiter=limit=0.74:attack=5:release=60:level=disabled",
                         "-ar", str(SR), "-c:a", "pcm_s24le", str(temporary)],
                        deadline=deadline, cancelled=cancelled)
                result = analyze(temporary, ffmpeg=ffmpeg, deadline=deadline, cancelled=cancelled, poll_seconds=.1,
                                 target_i=-14, target_tp=-2.5, target_lra=9)
                error = -14 - float(result["input_i"])
                if abs(error) <= .3 and float(result["input_tp"]) <= -2.4:
                    break
                gain += error
            if cancelled():
                raise RuntimeError("mastering cancelled before promotion")
            temporary.replace(final)
        finally:
            temporary.unlink(missing_ok=True)
    music_origin = {"synthesized": "Music: original synthesized signals, no sampled recording.",
                    "silence": "Music: none selected; no bed was mixed in.",
                    "track": "Music: a catalog track; see its available provenance record."}[music_provenance["mode"]]
    sfx_origin = ("Sound effects: Pixabay Content License, see assets/sfx/LICENSE-pixabay.md" if sfx_enabled
                 else "Sound effects: off (operator preference, 26 Oct).")
    # M-AU4: every audio asset actually used in this render, with its licence — the music bed
    # (or a note that none applies) plus one entry per distinct sound-effect cue actually placed.
    audio_licenses = [{"asset": "music", "mode": music_provenance["mode"], **(
        {"source_path": music_provenance.get("source_path"), "source_sha256": music_provenance.get("source_sha256"),
         "note": "catalog track; see the music catalog record for available provenance"}
        if music_provenance["mode"] == "track" else
        {"note": "original synthesized signals, no sampled recording — no external licence applies"}
        if music_provenance["mode"] == "synthesized" else
        {"note": "no music bed was mixed in"}
    )}]
    distinct_cues = sorted({event["cue"] for event in cues_placed})
    for cue_name in distinct_cues:
        audio_licenses.append({"asset": f"sfx:{cue_name}", **sfx.license_info(cue_name)})
    provenance = {"algorithm": f"{music_provenance['mode']} music bed" + (" plus licensed scene-cause sound effects" if sfx_enabled else ""),
                  "origin": f"{music_origin} {sfx_origin}",
                  "music": music_provenance, "music_peak_before_duck": .12, "speech_duck_maximum": .75,
                  "sfx_enabled": sfx_enabled, "sound_effects": cues_placed,
                  "sound_effects_dropped": cues_dropped,
                  "sound_effect_budget": {"max_per_minute": sfx_max_per_minute, "min_gap_s": sfx_min_gap_s},
                  "sound_effect_peak": sfx_peak,
                  "sound_effect_peak_measured": round(sfx_peak_measured, 4),
                  "sound_effect_variety": {"cues_placed": len(cues_placed), "distinct_cues_used": len(distinct_cues)},
                  "audio_licenses": audio_licenses,
                  "master_target_lufs": -14, "master_target_dbtp": -2.5,
                  "input_measurement": measured, "mastered_measurement": result, "mastering": "gain-matched true-peak limiter, up to 3 measured passes", "narration_sha256": file_hash(narration),
                  "mix_sha256": file_hash(final),
                  "rights_note": "Synthesis does not establish voice/model/font licensing; retain their provenance separately. "
                                 "Sound effects carry the Pixabay Content License named above, independent of voice/font/model licensing."}
    if voice_enabled or music_enabled or master_enabled:
        provenance["clear_narration"] = {"voice": voice_enabled, "music": music_enabled, "master": master_enabled}
        if music_enabled:
            provenance["clear_bed"] = clear_bed_info
            provenance["speech_duck_maximum"] = round(1 - 10 ** (-clear_master.DUCK_DEPTH_DB / 20), 4)
        if master_enabled:
            provenance.update({"mastering": report["mastering"], "master_target_dbtp": -2.0})
    health_voice = output / "voice.wav" if voice_enabled or music_enabled or master_enabled else narration
    provenance["narration_health"] = scan_wav(health_voice, scene_starts=scene_starts)
    provenance["music_under_speech"] = mix_health
    (output / "audio-provenance.json").write_text(json.dumps(provenance, indent=2) + "\n")
    return final
