"""The cut-out renderer as a Kahani ``Renderer``: ``CutoutRenderer(library)(render_plan, silent_video_path)``.

Voice, word timing, mix, captions timing and the finish stay in ``pipeline.kahani_short`` (the one production spine); this class only draws
the picture for the plan it is handed. It renders at 720x1280 and 24 frames per second and lets FFmpeg scale and retime to the delivery
size, and it records what each scene used (and any character the library lacks) in ``last_report``.
"""
from __future__ import annotations

import json
import subprocess
import threading
from pathlib import Path

from PIL import Image, ImageDraw

from tubeforge.rendering.cutout import catalog, qa, stage
from tubeforge.rendering.cutout.library import Library

INTERNAL_FPS = 24
CROSSFADE = 0.4
CAPTION_Y = 1085


class CutoutError(RuntimeError):
    pass


def _norm(text: str) -> str:
    from tubeforge.rendering.kahani.schema import normalize

    return normalize(text)


class CaptionPainter:
    """Phrase captions from the aligned chunks: key words gold, the spoken word slightly larger, two lines when wide."""

    def __init__(self) -> None:
        self._cache: dict[tuple[int, int], Image.Image] = {}

    def image(self, chunk_index: int, chunk, active: int) -> Image.Image:
        key = (chunk_index, active)
        if key not in self._cache:
            self._cache[key] = self._draw(chunk, active)
        return self._cache[key]

    def _draw(self, chunk, active: int) -> Image.Image:
        from tubeforge.media.watermark import load_font

        words = chunk.words
        image = Image.new("RGBA", (stage.W, stage.H), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        fonts = [load_font("inter", 800, 46 if i == active else 42, w.shown) for i, w in enumerate(words)]
        widths = [draw.textlength(w.shown, font=f) for w, f in zip(words, fonts)]
        gap = 14
        if sum(widths) + gap * (len(words) - 1) > stage.W - 60:
            half = (len(words) + 1) // 2
            lines = [list(range(half)), list(range(half, len(words)))]
        else:
            lines = [list(range(len(words)))]
        y = CAPTION_Y - (len(lines) - 1) * 30
        for line in lines:
            x = (stage.W - (sum(widths[i] for i in line) + gap * (len(line) - 1))) / 2
            for i in line:
                color = (255, 214, 64) if (words[i].hl or i == active) else (255, 255, 255)
                draw.text((x, y), words[i].shown, font=fonts[i], fill=color, stroke_width=5, stroke_fill=(15, 12, 24), anchor="ls")
                x += widths[i] + gap
            y += 62
        return image


class CutoutRenderer:
    def __init__(self, library_dir: Path, *, ffmpeg: str = "ffmpeg", strict: bool = True) -> None:
        self.library_dir = [Path(item) for item in library_dir] if isinstance(library_dir, (list, tuple)) else Path(library_dir)
        self.ffmpeg = ffmpeg
        self.strict = strict            # error findings stop the video; ``strict=False`` records them and renders anyway
        self.last_report: dict = {}

    def preflight(self, plan) -> list:
        """The picture checks on a plan alone (no voice, no frames): scene lengths are estimated from the word counts. Used to refuse a plan before it is queued."""
        library = Library(self.library_dir)
        missing = sorted({m.character_id for scene in plan.scenes for m in scene.cast} - set(library.manifest["characters"]))
        if missing:
            return [qa.Finding(qa.ERROR, "no-art", f"the cast library has no art for {missing}")]
        state, setups = stage.SceneState(), []
        for index, scene in enumerate(plan.scenes):
            beats = [(0.6, beat.action, beat.text) for beat in scene.beats]
            if scene.place_label and not any(action == "place_label" for _, action, _ in beats):
                beats.append((0.8, "place_label", scene.place_label))
            setups.append(stage.build_setup(index, scene, max(1.0, scene.word_count / 2.9), library, state, beats))
        return qa.check_plan(plan, setups, library)

    def _setups(self, render, library: Library) -> list[stage.SceneSetup]:
        by_scene: dict[int, list] = {}
        first = min((w.scene for w in render.words), default=0)
        for word in render.words:
            by_scene.setdefault(word.scene - first, []).append(word)
        state, setups = stage.SceneState(), []
        for timing, scene in zip(render.scenes, render.plan.scenes):
            words = by_scene.get(timing.index, [])
            beats = []
            for beat in scene.beats:
                target = _norm(beat.at_word)
                hit = next((w for w in words if target and (target in _norm(w.word) or _norm(w.word) in target)), None)
                beats.append(((hit.start - timing.start) if hit else 0.6, beat.action, beat.text))
            if scene.place_label and not any(a == "place_label" for _, a, _ in beats):
                beats.append((0.8, "place_label", scene.place_label))
            setups.append(stage.build_setup(timing.index, scene, max(0.1, timing.end - timing.start), library, state, beats))
        return setups

    def _report(self, render, setups: list[stage.SceneSetup], library: Library) -> dict:
        scenes, missing = [], []
        for setup, scene in zip(setups, render.plan.scenes):
            used = [{"character": layer.pose.character, "pose": layer.pose.pose, "eyes": layer.pose.eyes} for layer in setup.layers]
            absent = sorted({m.character_id for m in scene.cast} - {u["character"] for u in used} - set(library.manifest["characters"]))
            missing += absent
            scenes.append({"scene": setup.index + 1, "mode": setup.mode, "background": library.background_key(scene.setting.place, scene.setting.time_of_day),
                           "wanted": [{"character": m.character_id, "pose": m.pose} for m in scene.cast], "used": used, "missing": absent})
        return {"renderer": "cutout", "scenes": scenes, "missing_characters": sorted(set(missing)), "art_gaps": catalog.gaps(render.plan, library)}

    def __call__(self, render, silent_video: Path) -> None:
        library = Library(self.library_dir)
        setups = self._setups(render, library)
        self.last_report = self._report(render, setups, library)
        report_path = Path(silent_video).with_name("cutout-report.json")
        if self.last_report["missing_characters"]:
            raise CutoutError(f"the cast library has no art for {self.last_report['missing_characters']}; add them with a pose sheet or use another renderer")
        findings = qa.check_plan(render.plan, setups, library)
        self._finish_qa(findings, report_path, stage_name="before rendering")
        captions = CaptionPainter()
        chunks = list(render.chunks)
        total = round(render.duration * INTERNAL_FPS)
        command = [self.ffmpeg, "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{stage.W}x{stage.H}", "-framerate", str(INTERNAL_FPS), "-i", "-",
                   "-vf", f"scale={render.width}:{render.height}:flags=lanczos", "-r", str(render.fps), "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                   "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(silent_video)]
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        errors: list[bytes] = []
        threading.Thread(target=lambda: errors.append(process.stderr.read()), daemon=True).start()
        try:
            for frame in range(total):
                T = frame / INTERNAL_FPS
                index = max((i for i, s in enumerate(render.scenes) if s.start <= T), default=0)
                timing = render.scenes[index]
                t = T - timing.start
                image = stage.render_scene(setups[index], t)
                if index > 0 and t < CROSSFADE:
                    previous = render.scenes[index - 1]
                    before = stage.render_scene(setups[index - 1], previous.end - previous.start)
                    image = Image.blend(before, image, stage.ease(t / CROSSFADE))
                chunk_index = next((i for i, c in enumerate(chunks) if c.start - 0.05 <= T <= c.end + 0.25 and (i + 1 >= len(chunks) or chunks[i + 1].start > T)), None)
                if chunk_index is not None:
                    chunk = chunks[chunk_index]
                    active = max((i for i, w in enumerate(chunk.words) if w.start <= T), default=0)
                    image.alpha_composite(captions.image(chunk_index, chunk, active))
                process.stdin.write(image.convert("RGB").tobytes())
        finally:
            process.stdin.close()
            code = process.wait()
        if code or not Path(silent_video).is_file():
            raise CutoutError(f"ffmpeg failed: {(errors[0] if errors else b'').decode(errors='replace')[-300:]}")
        findings += qa.check_video(silent_video, ffmpeg=self.ffmpeg)
        self._finish_qa(findings, report_path, stage_name="after rendering")

    def _finish_qa(self, findings: list, report_path: Path, *, stage_name: str) -> None:
        """Record every finding in the report; stop on errors when strict."""
        self.last_report["qa"] = [f.as_dict() for f in findings]
        report_path.write_text(json.dumps(self.last_report, indent=1, ensure_ascii=False))
        errors = [f for f in findings if f.level == qa.ERROR]
        if errors and self.strict:
            listed = "; ".join(f"scene {f.scene}: {f.message}" if f.scene else f.message for f in errors[:5])
            raise CutoutError(f"{len(errors)} picture check(s) failed {stage_name}: {listed}" + (" ..." if len(errors) > 5 else ""))
