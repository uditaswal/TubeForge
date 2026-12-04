"""Checks that run before and after a cut-out render, so a wrong picture is caught here and not by the operator.

Before rendering (``check_plan``, from the plan, the chosen art and the narration): a character the narration names but the scene does not show;
closed eyes on a standing figure; a prop-carrying pose with nothing to carry (or a pose cut from a carrying pose, whose hands are still posed for it);
a lying figure in a waking line; a requested expression the library lacks; a figure reaching into the caption band; the same picture twice in a row; an empty scene.
After rendering (``check_video``, from the frames): black bars, black frames, and frozen stretches.

``error`` findings stop the video; ``warn`` findings are recorded and shown. Everything is deterministic and local.
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import asdict, dataclass

import numpy as np

from tubeforge.rendering.cutout import stage
from tubeforge.rendering.cutout.library import EXPRESSION_ALIAS

ALIASES = {
    "hanuman": {"हनुमान", "पवनपुत्र", "अंजनेय", "बजरंगबली"},
    "rama": {"राम", "श्रीराम", "रघुनंदन", "रघुनन्दन"},
    "lakshmana": {"लक्ष्मण", "सौमित्र"},
    "jambavan": {"जाम्बवान", "जामवंत", "जाम्बवंत", "जांबवान"},
    "sita": {"सीता", "जानकी"},
    "ravana": {"रावण", "दशानन"},
}
WAKING = ("जागे", "जाग उठे", "उठ बैठे", "होश में आ", "उठता है", "जागा")
HURT = ("बेहोश", "घायल", "मूर्छित", "मूर्छा")
FLIGHT = ("उड़े", "उड़", "उड़ान", "उड़ चले", "उड़ता")
_WORD = re.compile(r"[ऀ-ॿ\w]+")
CHILD_WORDS = {"बच्चा", "बच्चे", "बच्चों", "बच्ची", "शिशु", "नवजात", "बालक"}   # baby words only: पुत्र/बेटा are also kinship terms
LONG_SCENE_WARN, LONG_SCENE_ERROR = 26, 34   # words in one scene (about 9 and 12 s) with nothing changing on screen
ERROR, WARN = "error", "warn"


@dataclass(frozen=True)
class Finding:
    level: str
    code: str
    message: str
    scene: int | None = None

    def as_dict(self) -> dict:
        return asdict(self)


def named_characters(narration: str, plan_characters, available: set[str], library_names: dict[str, set[str]] | None = None, *, require_art: bool = True) -> set[str]:
    """Characters the narration names (whole words only, so 'रामायण' is not 'राम'). ``require_art`` keeps only those the library can draw;
    with False the names of the library's manifest count even when that character has no art, so a missing figure is reported and not skipped."""
    words = set(_WORD.findall(narration))
    names = {key: set(values) for key, values in ALIASES.items()}
    for key, values in (library_names or {}).items():
        names.setdefault(key, set()).update(values)
    for character in plan_characters or []:
        first = (character.display_name or "").split()
        names.setdefault(character.id, set()).update(w for w in first[:1] if len(w) > 2)
    return {key for key, values in names.items() if (key in available or not require_art) and values & words}


def check_plan(plan, setups: list[stage.SceneSetup], library) -> list[Finding]:
    findings: list[Finding] = []
    available = set(library.manifest["characters"])
    previous: tuple | None = None
    for setup, scene in zip(setups, plan.scenes):
        number = setup.index + 1
        shown = {layer.pose.character for layer in setup.layers}
        shown_bases = {library.base_character(name) for name in shown} | shown
        text = scene.narration
        if not setup.layers:
            findings.append(Finding(ERROR, "empty-scene", "nothing is drawn in this scene", number))
        for name in sorted(named_characters(text, plan.characters, available, library.names(), require_art=False) - shown_bases):
            if name not in available:
                findings.append(Finding(ERROR, "named-without-art", f"the narration names {name} but the library has no art for them: draw them or do not name them", number))
            else:
                findings.append(Finding(ERROR, "named-not-shown", f"the narration names {name} but the scene shows {sorted(shown) or 'nobody'}", number))
        if set(_WORD.findall(text)) & CHILD_WORDS and not any(library.shows_child(layer.pose.character) for layer in setup.layers):
            findings.append(Finding(ERROR, "child-not-shown", "the narration speaks of a child but no figure in the scene shows one (use a character whose art holds or is the baby)", number))
        words = scene.word_count
        if words > LONG_SCENE_WARN and len(setup.layers) <= 2 and not scene.beats:
            level = ERROR if words > LONG_SCENE_ERROR else WARN
            findings.append(Finding(level, "long-static-scene", f"{words} words (about {words / 2.9:.0f} s) on one picture with no beat: split the scene or add a beat", number))
        for layer in setup.layers:
            pose = layer.pose
            if pose.eyes == "closed" and pose.pose != "lie":
                findings.append(Finding(ERROR, "eyes-closed", f"{pose.character} {pose.pose} has closed eyes", number))
            if pose.holds and not setup.carrying:
                findings.append(Finding(ERROR, "prop-without-carrier", f"{pose.character} {pose.pose} carries the {pose.holds} but the scene is not a lift or carry", number))
            if pose.needs_native:
                findings.append(Finding(ERROR, "hand-posed-for-missing-prop", f"{pose.character} {pose.pose} was cut from a carrying pose: the hands are still posed to hold something; generate a native pose", number))
            if EXPRESSION_ALIAS.get(layer.wanted_expression, layer.wanted_expression) not in {"calm", pose.expression}:
                findings.append(Finding(WARN, "expression-missing", f"{pose.character} should look {layer.wanted_expression} but the library only has {pose.expression} for {pose.pose}", number))
            if setup.mode == "idle":
                box = _bottom(layer)
                if box > stage.CAPTION_BAND[0]:
                    findings.append(Finding(ERROR, "caption-overlap", f"{pose.character} {pose.pose} reaches y={box:.0f}, into the caption band from {stage.CAPTION_BAND[0]}", number))
        lying = [layer for layer in setup.layers if layer.pose.pose == "lie"]
        if lying and any(word in text for word in WAKING):
            findings.append(Finding(ERROR, "lying-while-waking", "the line says they wake or rise but they are shown lying down", number))
        if not lying and any(word in text for word in HURT) and {"rama", "lakshmana"} & shown:
            findings.append(Finding(WARN, "hurt-not-shown", "the line says they are unconscious or hurt but nobody is shown lying", number))
        if any(word in text for word in FLIGHT) and setup.mode not in {"fly", "lift"}:
            findings.append(Finding(WARN, "flight-not-shown", "the line says someone flies but the scene is not a flight", number))
        signature = (setup.mode, setup.time_of_day, tuple((layer.pose.character, layer.pose.pose, layer.pose.expression) for layer in setup.layers))
        if previous is not None and signature == previous:
            findings.append(Finding(WARN, "same-as-previous", "the same picture as the previous scene (same figures, pose and mode)", number))
        previous = signature
    return findings


def _bottom(layer: stage.Layer) -> float:
    return layer.bottom + 4


def check_video(path, *, ffmpeg: str = "ffmpeg", fps: int = 2) -> list[Finding]:
    """Black bars, black frames and frozen stretches, from the frames sampled at ``fps`` per second."""
    width, height = 72, 128
    result = subprocess.run([ffmpeg, "-v", "error", "-i", str(path), "-vf", f"fps={fps},scale={width}:{height},format=gray", "-f", "rawvideo", "-"],
                            capture_output=True, timeout=300)
    data = np.frombuffer(result.stdout, np.uint8)
    count = len(data) // (width * height)
    if result.returncode or count < 2:
        return [Finding(ERROR, "video-unreadable", "the rendered video could not be sampled")]
    frames = data[:count * width * height].reshape(count, height, width).astype(np.float32)
    findings: list[Finding] = []
    edge = max(2, round(width * 0.05))
    bars = [i for i in range(count) if frames[i][:, :edge].mean() < 10 or frames[i][:, -edge:].mean() < 10]
    bars = [i for i in bars if frames[i][:, edge:-edge].mean() > 35]
    if len(bars) >= 2:
        findings.append(Finding(ERROR, "black-bars", f"a black strip at the side of the frame in {len(bars)} samples (first at {bars[0] / fps:.1f} s)"))
    dark = [i for i in range(count) if frames[i].mean() < 5 and fps * 0.5 <= i < count - fps * 0.5]
    if dark:
        findings.append(Finding(ERROR, "black-frame", f"a black frame at {dark[0] / fps:.1f} s"))
    run, longest, start = 0, 0, 0
    for i in range(1, count):
        if np.abs(frames[i] - frames[i - 1]).mean() < 0.35:
            run += 1
            if run > longest:
                longest, start = run, i - run
        else:
            run = 0
    if longest >= 8 * fps:
        findings.append(Finding(WARN, "frozen-stretch", f"the picture is nearly still for {longest / fps:.0f} s from {start / fps:.0f} s"))
    return findings
