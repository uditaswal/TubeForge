#!/usr/bin/env python3
"""Deterministic pre-delivery checks for one TubeForge job folder (the failures we have already hit once).

Usage: python .agents/skills/om-video-quality/qa_check.py data/artifacts/<job_id> [--json]
Exit status 1 when any FAIL is reported. WARN items need a human look. This reads artifacts only; it renders,
publishes and approves nothing, and passing it is not creative acceptance (still look at the frames).
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

CARD_HEADING_LIMIT = 30          # rendering/animated_card.py
TARGET_TOLERANCE = 0.40          # core/config.py target_duration_tolerance_ratio
SHORTS_SECONDS = (30.0, 120.0)   # reference-short-v1 profile (30-120 s, default 60)
WORDS_PER_SECOND = (1.9, 3.5)    # Kokoro ~2.3, Piper ~2.7; the measured reference reel runs 3.2 (docs/reference-audio-analysis.md)
LOUDNESS = {"reference": (-15.0, -13.0, -1.5), "legacy": (-16.5, -12.5, -1.0)}  # min LUFS, max LUFS, max true peak
# HyperFrames craft thresholds, ported from its own check (video-quality review §4.1/§4.6):
# a line meant to be read holds 0.5s + 0.3s/word; warn under 75% of that. A scene holding the
# same thing on screen for over 3s with nothing changing reads as a slideshow.
HOLD_BASE_SECONDS, HOLD_PER_WORD_SECONDS, HOLD_WARN_FRACTION = 0.5, 0.3, 0.75
DEAD_STRETCH_SECONDS = 3.0
STOP = frozenset("a an the and or but so of to in on for with by is are was were be it its this that your you we our at as from".split())


def load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def content(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", text.casefold()) if w not in STOP}


REEL_MIN_WORDS_PER_SECOND = 3.0  # the reference reel runs 3.18 words/s including its pauses (its pauses themselves cannot be measured: the bed fills them)


def silence_share(wav: Path) -> float | None:
    """Share of a narration stem spent in silences of 0.15 s or more (-38 dB), via ffmpeg silencedetect. None when it cannot be measured."""
    try:
        out = subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-i", str(wav), "-af", "silencedetect=noise=-38dB:d=0.15", "-f", "null", "-"],
                             capture_output=True, text=True, timeout=120).stderr
        match = re.search(r"Duration: (\d+):(\d+):([\d.]+)", out)
        total = int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
        silent = sum(float(v) for v in re.findall(r"silence_duration: ([\d.]+)", out))
        return silent / total if total else None
    except (OSError, AttributeError, ValueError, subprocess.SubprocessError):
        return None


def duration(video: Path) -> float | None:
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                             capture_output=True, text=True, timeout=30, check=True).stdout.strip()
        return float(out)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def check(job: Path, profile: str | None = None) -> list[tuple[str, str, str]]:
    if profile == "clip" or (profile is None and (job / "clip_manifest.json").is_file()):
        from tubeforge.pipeline.clip_quality import validate, options
        report = validate(job / "final.mp4", **options(load(job / "clip_plan.json") or {}))
        fingerprint = [("PASS", "clip_checksum", report["final_checksum_sha256"])] if "final_checksum_sha256" in report else []
        return fingerprint + [("FAIL" if item["severity"] == "error" else "PASS", item["code"], item["message"])
                for item in report["findings"]]
    results: list[tuple[str, str, str]] = []
    add = lambda level, name, detail: results.append((level, name, detail))  # noqa: E731
    request = load(job / "effective_content_request.json") or {}
    package = load(job / "content_package.json")
    if not package:
        return [("FAIL", "script", "content_package.json is missing or unreadable")]
    reference = bool(package.get("reference_short"))
    video = next((p for p in (job / "final.mp4", job / "preview.mp4") if p.is_file()), None)
    narration = " ".join(s.get("narration", "") for s in package.get("script_sections", [])) or \
        " ".join(s.get("vo", "") for s in (package.get("reference_short") or {}).get("scenes", []))
    words = len(narration.split())
    seconds = duration(video) if video else None
    target = float(request.get("target_duration_seconds") or 0)
    if seconds is None:
        add("WARN", "duration", "no video or ffprobe available; duration not checked")
    else:
        if reference:
            ok = SHORTS_SECONDS[0] <= seconds <= SHORTS_SECONDS[1]
            add("PASS" if ok else "FAIL", "duration", f"{seconds:.1f}s, Shorts window {SHORTS_SECONDS[0]:.0f}–{SHORTS_SECONDS[1]:.0f}s")
        elif target:
            ok = abs(seconds - target) <= target * TARGET_TOLERANCE
            add("PASS" if ok else "FAIL", "duration", f"{seconds:.1f}s vs target {target:.0f}s (±{TARGET_TOLERANCE:.0%})")
        speaking_rate = None
        if words:
            rate = words / seconds
            speaking_rate = rate
            ok = WORDS_PER_SECOND[0] <= rate <= WORDS_PER_SECOND[1]
            add("PASS" if ok else "WARN", "speaking-rate", f"{words} words / {seconds:.1f}s = {rate:.2f} words/s (expect {WORDS_PER_SECOND[0]}–{WORDS_PER_SECOND[1]})")
    contract = load(job / "scene_contract.json") or {}
    long_headings = [r.get("heading") for r in contract.get("scenes", contract.get("rows", [])) if r.get("card_cues") and len(r.get("heading") or "") > CARD_HEADING_LIMIT]
    add("FAIL" if long_headings else "PASS", "card-headings", f"{len(long_headings)} animated-card heading(s) over {CARD_HEADING_LIMIT} characters")
    qa = load(job / "final.qa.json") or load(job / "preview.qa.json") or {}
    report = load(job / "quality_report.json") or {}
    native = load(job / "final_manifest.json") or load(job / "preview_manifest.json") or {}
    measured = native.get("metadata") or native.get("probe") or native.get("validation") or {}
    loud = ((report.get("reference_qa") or {}).get("loudness")) or ((measured.get("audio_loudness") or {}).get("encoded")) or None
    if loud:
        low, high, peak = LOUDNESS["reference" if reference else "legacy"]
        ok = low <= loud["input_i"] <= high and loud["input_tp"] <= peak
        add("PASS" if ok else "FAIL", "loudness", f"{loud['input_i']:.1f} LUFS, true peak {loud['input_tp']:.1f} dBTP (window {low}..{high}, peak ≤ {peak})")
    elif not qa:
        add("WARN", "loudness", "no quality report found; loudness not checked")
    meta = package.get("metadata") or {}
    titles = meta.get("title_options") or []
    add("PASS" if titles and all(0 < len(t) <= 100 for t in titles) else "FAIL", "titles", f"{len(titles)} options, each 1–100 characters")
    brief = package.get("thumbnail_brief") or {}
    hook = ""
    if reference:
        first = package["reference_short"]["scenes"][0]
        hook = " ".join([first.get("vo", ""), *(first.get("headline") or [])])
        if len(first.get("vo", "").split()) > 14:
            add("WARN", "hook-length", "the hook narration is over 14 words")
    if reference:
        scenes = package["reference_short"]["scenes"]
        first, last = scenes[0], scenes[-1]
        if re.search(r"^\W*(hi|hello|hey|welcome|what'?s up|in this video|today (we|i)|guys)\b", first.get("vo", ""), re.I):
            add("FAIL", "hook-greeting", f"scene 1 opens with a greeting or intro: {first['vo'][:40]!r}")
        if last.get("template") == "loop":
            follow = re.search(r"\b(follow|subscribe)\b", " ".join([last.get("vo", ""), *last.get("headline", []), *last.get("chips", [])]), re.I)
            same = (last.get("headline"), last.get("chips"), last.get("icon"), last.get("logo")) == (first.get("headline"), first.get("chips"), first.get("icon"), first.get("logo"))
            open_end = not re.search(r"[.!?\u2026]\W*$", last.get("vo", "").strip())
            ok = same and open_end and not follow
            add("PASS" if ok else "FAIL", "loop-ending", f"last scene repeats scene 1 frame: {same}; open-ended sentence: {open_end}; no follow request: {not follow}")
        elif last.get("template") == "cta" and re.match(r"^\W*(comment|vote|pick|tell|argue|drop|reply)\b", " ".join(last.get("headline", [last.get("headline", "")]) if isinstance(last.get("headline"), list) else [last.get("headline", "")]), re.I):
            follow = re.search(r"\b(follow|subscribe)\b", " ".join([last.get("vo", ""), str(last.get("headline", ""))]), re.I)
            ok = last.get("vo", "").strip().endswith("?") and not follow
            add("PASS" if ok else "FAIL", "debate-ending", f"closing comment question: {last.get('vo', '').strip().endswith('?')}; no follow request: {not follow}")
        else:
            add("WARN", "loop-ending", f"ends with a {last.get('template')} scene, not a loop (legacy follow ending)")
        timeline = load(job / "reference" / "timeline.json")
        if timeline and timeline.get("scenes"):
            for index, (scene, timing) in enumerate(zip(scenes, timeline["scenes"], strict=False)):
                hold = timing.get("end", 0) - timing.get("start", 0)
                word_count = len(scene.get("vo", "").split())
                required = HOLD_BASE_SECONDS + HOLD_PER_WORD_SECONDS * word_count
                if hold < required * HOLD_WARN_FRACTION:
                    add("WARN", "line-unread", f"scene {index + 1} ({scene.get('template')}): holds {hold:.1f}s for {word_count} words "
                                               f"(wants ~{required:.1f}s; HyperFrames motion.md Holds)")
                # Word timestamps in timeline.json are absolute (global) time; make them
                # scene-relative before measuring gaps, or every later scene's gap grows with
                # its position in the video instead of reflecting what actually changes on screen.
                scene_start = timing.get("start", 0)
                words = timing.get("words") or []
                reveal_at = [words[i]["start"] - scene_start for i in scene.get("reveal_words", []) if i < len(words)]
                checkpoints = [0.0, *reveal_at, hold]
                gaps = [b - a for a, b in zip(checkpoints, checkpoints[1:])]
                stretch = max(gaps) if gaps else 0.0
                if stretch > DEAD_STRETCH_SECONDS:
                    add("WARN", "dead-stretch", f"scene {index + 1} ({scene.get('template')}): {stretch:.1f}s with nothing new revealed "
                                                f"(> {DEAD_STRETCH_SECONDS:.0f}s reads as a slideshow; HyperFrames review.md dead_stretch)")
        else:
            add("WARN", "line-unread", "no reference/timeline.json; scene hold times not checked")
        audio_provenance = load(job / "reference" / "mix" / "audio-provenance.json")
        narration_health = (audio_provenance or {}).get("narration_health") or {}
        if narration_health:
            nh_warnings = narration_health.get("warnings", [])
            clipping = [w for w in nh_warnings if w["kind"] == "clipping"]
            silence = [w for w in nh_warnings if w["kind"] == "silence"]
            jumps = [w for w in nh_warnings if w["kind"] in ("loud", "quiet")]
            add("FAIL" if clipping else "PASS", "audio-clipping", f"{len(clipping)} clipped window(s) in the narration")
            add("FAIL" if silence else "PASS", "audio-silence", f"{len(silence)} long silent gap(s) (≥{1.0:.0f}s) in the narration")
            add("WARN" if jumps else "PASS", "audio-level-jumps", f"{len(jumps)} abrupt scene-level change(s) ({sum(1 for w in jumps if w['kind'] == 'loud')} loud, {sum(1 for w in jumps if w['kind'] == 'quiet')} quiet)")
        else:
            add("WARN", "audio-health", "no narration_health in audio-provenance.json; clipping/silence/level-jump checks not run (job predates M-AU6 or isn't a reference Short)")
        music_under_speech = (audio_provenance or {}).get("music_under_speech")
        if music_under_speech:
            masked = music_under_speech.get("windows_masked", 0)
            add("WARN" if masked else "PASS", "music-under-speech",
                f"{len(music_under_speech.get('warnings', []))} stretch(es) where the music bed sits within "
                f"{music_under_speech.get('mask_margin_db', 12):.0f} dB of active speech")
        elif audio_provenance is not None:
            add("WARN", "music-under-speech", "audio-provenance.json has no music_under_speech (renderer predates M-AU6)")
        cues = (audio_provenance or {}).get("sound_effects")
        # sfx_enabled is off by default since 26 Oct (operator preference, heard on a real
        # render and asked off) — an empty cue list then is the intended state, not a finding.
        sfx_enabled = (audio_provenance or {}).get("sfx_enabled", True)
        if cues:
            distinct = {cue.get("cue") for cue in cues}
            ok = len(distinct) >= min(2, len(cues))
            peak = (audio_provenance or {}).get("sound_effect_peak_measured")
            peak_text = f", measured peak {peak:.3f}" if peak is not None else ""
            add("PASS" if ok else "WARN", "sfx-variety", f"{len(cues)} cut(s), {len(distinct)} distinct sound effect(s) ({sorted(distinct)}){peak_text}")
            if peak is not None and peak > 0.35:
                add("FAIL", "sfx-peak", f"measured sound-effect peak {peak:.3f} exceeds 0.35 — louder than the modest, caused-SFX design intends")
        elif audio_provenance is not None and sfx_enabled:
            add("WARN", "sfx-variety", "audio-provenance.json has no sound_effects list (renderer predates the caused-SFX pipeline)")
        delivery = (audio_provenance or {}).get("delivery")
        share = silence_share(job / "reference" / "mix" / "voice.wav") if (job / "reference" / "mix" / "voice.wav").is_file() else None
        if share is not None:
            add("PASS", "pause-share", f"{share * 100:.0f}% of the narration stem is silence in gaps of 0.15 s or more ({delivery or 'standard'} delivery; informational: the reference's own pauses cannot be measured)")
        if delivery == "reel" and speaking_rate is not None:
            add("PASS" if speaking_rate >= REEL_MIN_WORDS_PER_SECOND else "WARN", "reel-pace",
                f"{speaking_rate:.2f} words/s; the measured reference runs 3.18 including its pauses (reel delivery expects at least {REEL_MIN_WORDS_PER_SECOND})")
        if delivery == "reel":
            booms = [c for c in (cues or []) if c.get("cue") == "closing-boom"]
            add("PASS" if booms else "WARN", "closing-beat",
                f"closing boom at {booms[0].get('at_seconds')} s after a beat of silence" if booms else "reel delivery recorded no closing boom (music fade, silence, boom)")
        audio_licenses = (audio_provenance or {}).get("audio_licenses")
        if audio_licenses is not None:
            add("PASS", "audio-licence-trail", f"{len(audio_licenses)} audio asset(s) recorded with source/licence (M-AU4)")
        elif audio_provenance is not None:
            add("WARN", "audio-licence-trail", "audio-provenance.json has no audio_licenses list (renderer predates M-AU4)")
    for text in brief.get("text_options", []):
        overlap = content(text) & content(hook)
        words_in = len(text.split())
        bad = words_in > 3 or (hook and content(text) and len(overlap) / len(content(text)) >= .6)
        add("FAIL" if bad else "PASS", "thumbnail-text", f"{text!r}: {words_in} word(s), {'repeats the hook' if hook and overlap and len(overlap) / max(1, len(content(text))) >= .6 else 'distinct from the hook'}")
    thumb = load(job / "publishing" / "thumbnail.json")
    if thumb:
        path = job / "publishing" / thumb["file"]
        size = path.stat().st_size if path.is_file() else 0
        add("PASS" if 0 < size <= 2_000_000 else "FAIL", "thumbnail-file", f"{thumb['file']} {size} bytes (YouTube limit 2,000,000)")
        text = thumb.get("text") or ""
        if hook and text and len(content(text) & content(hook)) / max(1, len(content(text))) >= .6:
            add("WARN", "thumbnail-vs-frame", "the thumbnail headline repeats the hook text shown on screen; pick a later video moment or other words")
    else:
        add("WARN", "thumbnail-file", "no thumbnail composed yet (open the job on the Publishing page)")
    description = (meta.get("description") or "").strip()
    add("PASS" if description and len(description) <= 5000 and "<" not in description and ">" not in description else "FAIL", "description", f"{len(description)} characters, no angle brackets")
    return results


def main(argv: list[str]) -> int:
    paths = [a for a in argv[1:] if not a.startswith("--")]
    if not paths or not Path(paths[0]).is_dir():
        print(__doc__)
        return 2
    profile = next((arg.split("=", 1)[1] for arg in argv if arg.startswith("--profile=")), None)
    if profile not in {None, "clip"}:
        print("Unknown QA profile")
        return 2
    results = check(Path(paths[0]), profile)
    if "--json" in argv:
        print(json.dumps([{"level": l, "check": n, "detail": d} for l, n, d in results], indent=1))
    else:
        for level, name, detail in results:
            print(f"{level:4} {name:18} {detail}")
    return 1 if any(level == "FAIL" for level, _, _ in results) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
