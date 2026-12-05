"""Silent Illustrated Cuts video: one ffmpeg filter_complex_script, hard cuts via concat, slow push per shot, phrase captions."""
from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from difflib import SequenceMatcher
from collections.abc import Callable, Sequence
from pathlib import Path

from tubeforge.media.word_timing import AlignedWord
from tubeforge.rendering.shorts.encode import RenderCancelled, checked

from .schema import IllustratedPlan
from .shots import CROPS, Shot

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
PUSH = 0.07                      # total zoom travel inside one shot
CAPTION_LEAD, CAPTION_TAIL = 0.1, 0.15
MAX_SECONDS = 600.0


def escape_drawtext(text: str) -> str:
    """Safe inside text='...' of drawtext: apostrophes are dropped (cannot live in single quotes); backslash, colon, percent escaped."""
    text = text.replace("'", "").replace('"', "")
    return text.replace("\\", "\\\\").replace(":", "\\:").replace("%", "\\%")


@dataclass(frozen=True)
class PhraseTiming:
    phrase: str
    start: float
    end: float
    words: tuple[AlignedWord, ...]

    @property
    def timing_source(self) -> str:
        if not self.words:
            return "proportional"
        if self.words[0].source == "estimate" or self.words[-1].source == "estimate":
            return "partial"
        return "aligned"


# Spelling keys for matching Hindi to informal Roman captions. Ignore vowel length,
# inherent schwas and aspiration variants, but keep the original text for display.
_ROMAN = str.maketrans(dict(zip(
    "अआइईउऊऋएऐओऔािीुूृेैोौंँकखगघङचछजझञटठडढणतथदधनपफबभमयरलवशषसह",
    "a a i i u u ri e ai o au a i i u u ri e ai o au n n k kh g gh n ch ch j jh n t th d dh n t th d dh n p ph b bh m y r l v sh sh s h".split(),
    strict=True)))


def _key(word: str) -> str:
    roman = re.sub(r"[^a-z0-9]", "", word.lower().translate(_ROMAN))
    key = re.sub(r"(.)\1+", r"\1", roman.replace("ee", "i").replace("oo", "u").replace("w", "v"))
    return key.replace("a", "").replace("h", "") or roman


def _word_pairs(display: list[str], spoken: list[str]) -> list[tuple[int, int]]:
    """Ordered token alignment. Gaps allow omitted words and substitutions allow loose romanization."""
    left, right = list(map(_key, display)), list(map(_key, spoken))
    cost = [[float(i + j) for j in range(len(right) + 1)] for i in range(len(left) + 1)]
    moves = {}
    for i, a in enumerate(left, 1):
        for j, b in enumerate(right, 1):
            similarity = SequenceMatcher(None, a, b).ratio()
            cost[i][j], moves[i, j] = min(
                (cost[i-1][j-1] + 1.5 * (1 - similarity), 0),
                (cost[i][j-1] + 1, 1), (cost[i-1][j] + 1, 2))
    i, j = len(left), len(right)
    pairs = []
    while i and j:
        move = moves[i, j]
        if move == 0:
            pairs.append((i-1, j-1))
        if move != 1:
            i -= 1
        if move != 2:
            j -= 1
    return pairs[::-1]


def phrase_timings(phrases: Sequence[str], start: float, end: float, words: Sequence[AlignedWord],
                   *, scene: int = 0, count_bars: bool = False) -> list[PhraseTiming]:
    """Resolve each display phrase against this scene's words on the absolute narration clock."""
    owners, tokens = [], []
    for i, phrase in enumerate(phrases):
        for token in phrase.replace("|", " ").split():
            if any(c.isalnum() for c in token):
                owners.append(i)
                tokens.append(token)
    groups: list[list[AlignedWord]] = [[] for _ in phrases]
    if any(w.source != "estimate" for w in words):
        for display, spoken in _word_pairs(tokens, [w.word for w in words]):
            word = words[spoken]
            if min(end, word.end) > max(start, word.start):
                groups[owners[display]].append(word)

    # Keep an estimated edge on a partially measured phrase. Otherwise the cue
    # would vanish in the middle of its text when one sentence failed alignment.
    groups = [g if any(w.source != "estimate" for w in g) else [] for g in groups]
    result = []
    i = 0
    while i < len(phrases):
        if groups[i]:
            group = groups[i]
            cue = PhraseTiming(phrases[i], max(start, group[0].start), min(end, group[-1].end), tuple(group))
            if cue.timing_source == "partial":
                logging.getLogger(__name__).warning("Scene %d phrase %d: missing word timing at a caption edge; using line estimate",
                                                    scene + 1, i + 1)
            result.append(cue)
            i += 1
            continue
        first = i
        while i < len(phrases) and not groups[i]:
            i += 1
        a = result[-1].end if result else start + CAPTION_LEAD
        b = groups[i][0].start if i < len(phrases) else end - CAPTION_TAIL
        if b - a < 0.3:
            a = result[-1].end if result else start
            b = groups[i][0].start if i < len(phrases) else end
        logging.getLogger(__name__).warning("Scene %d phrases %d-%d: no measured word timing; proportional caption split",
                                            scene + 1, first + 1, i)
        chunk = phrases[first:i]
        weights = [len(p if count_bars else p.replace("|", "")) for p in chunk]
        duration = b - a
        total = sum(weights)
        for phrase, weight in zip(chunk, weights, strict=True):
            stop = a + duration * weight / total
            result.append(PhraseTiming(phrase, a, stop, ()))
            a = stop
    return result


def caption_events(plan: IllustratedPlan, scene_times: Sequence[tuple[float, float]],
                   words: Sequence[AlignedWord] = ()) -> list[tuple[float, float, list[str]]]:
    return [(cue.start, cue.end, cue.phrase.split("|"))
            for i, (scene, (a, b)) in enumerate(zip(plan.scenes, scene_times, strict=True))
            for cue in phrase_timings(scene.caption_lines, a, b, [w for w in words if w.scene == i], scene=i)]


def build_filter_script(plan: IllustratedPlan, shots: Sequence[Shot], scene_times: Sequence[tuple[float, float]], *,
                        width: int, height: int, fps: int, font: str = FONT, events=None) -> str:
    big_w, big_h = round(width * 1.1 / 2) * 2, round(height * 1.1 / 2) * 2
    parts = []
    for n, shot in enumerate(shots):
        cx, cy, cs = CROPS[shot.framing]
        frames = int(shot.dur * fps) + 2
        z = f"1+{PUSH}*on/{frames}" if n % 2 == 0 else f"1+{PUSH}-{PUSH}*on/{frames}"
        parts.append(
            f"[{n}:v]crop='min(iw,ih*9/16)':'min(ih,iw*16/9)',crop=iw*{cs}:ih*{cs}:iw*{cx}:ih*{cy},"
            f"scale={big_w}:{big_h}:flags=lanczos,"
            f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={width}x{height}:fps={fps},"
            f"setsar=1,trim=duration={shot.dur:.3f},setpts=PTS-STARTPTS[v{n}]")
    parts.append("".join(f"[v{n}]" for n in range(len(shots))) + f"concat=n={len(shots)}:v=1:a=0[cat]")
    size = max(8, round(60 * height / 1920))
    border = max(1, round(7 * height / 1920))
    draws = []
    if events is None:
        events = caption_events(plan, scene_times)
    for t0, t1, lines in events:
        for k, line in enumerate(lines):
            y = f"h-{round((500 - k * 98) * height / 1920)}"
            draws.append(f"drawtext=fontfile={font}:text='{escape_drawtext(line)}':fontcolor=yellow:fontsize={size}:"
                         f"borderw={border}:bordercolor=black:x=(w-text_w)/2:y={y}:enable='gte(t,{t0:.3f})*lt(t,{t1:.3f})'")
    parts.append("[cat]" + ",".join(draws or ["null"]) + "[vout]")
    return ";\n".join(parts)


def render_silent(plan: IllustratedPlan, shots: Sequence[Shot], scene_times: Sequence[tuple[float, float]],
                  image_paths: Sequence[Path], out: Path, *, width: int = 1080, height: int = 1920, fps: int = 24,
                  ffmpeg: str = "ffmpeg", cancelled: Callable[[], bool] = lambda: False, font: str = FONT,
                  nice: int = 10, events=None) -> Path:
    """Write the silent H.264 video to ``out`` (atomically). Raises RenderCancelled when ``cancelled()`` turns true."""
    if len(image_paths) != len(plan.scenes) or len(scene_times) != len(plan.scenes):
        raise ValueError("need one image and one (start, end) per scene")
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    script = out.parent / f"{out.stem}.filter.txt"
    script.write_text(build_filter_script(plan, shots, scene_times, width=width, height=height, fps=fps, font=font, events=events), encoding="utf-8")
    total = scene_times[-1][1]
    inputs: list[str] = []
    for shot in shots:
        inputs += ["-framerate", str(fps), "-loop", "1", "-t", f"{1.0 / fps + 0.001:.4f}", "-i", str(image_paths[shot.scene_index])]
    pending = out.with_name(f"{out.stem}.part{out.suffix}")
    command = ["nice", "-n", str(nice), ffmpeg, "-v", "error", "-y", *inputs, "-filter_complex_script", str(script),
               "-map", "[vout]", "-t", f"{total:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
               "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(pending)]
    try:
        if cancelled():
            raise RenderCancelled("local render cancelled")
        checked(command, deadline=time.monotonic() + MAX_SECONDS, cancelled=cancelled)
        pending.replace(out)
    finally:
        pending.unlink(missing_ok=True)
    return out
