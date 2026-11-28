"""Render a kahani plan with HyperFrames: the reel's TSX templates, driven by the plan's timeline and beats.

``reel_timeline`` and ``reel_beats`` adapt a ``RenderPlan`` (pipeline/kahani_short.py) to the data the TSX reads
(``reels/rani-lakshmibai/src/timeline.tsx`` and ``beats.ts``). ``HyperFramesRenderer`` bundles the whole reel composition with esbuild
(a small ``remotion`` shim stands in for Remotion), writes a HyperFrames project and renders a silent MP4. See
``docs/evidence/kahani/t4-hyperframes-spike.md`` for the equivalence evidence.

Build-time tools (not in the worker image yet): node, ``esbuild``, ``react``, ``react-dom`` resolvable through ``node_path``.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from tubeforge.rendering.hyperframes_proto import cli
from tubeforge.rendering.kahani import captions

REPO = Path(__file__).resolve().parents[4]
ASSETS = Path(__file__).resolve().parents[2] / "assets" / "hyperframes"
SPIKE = ASSETS / "kahani" / "spike"
DEFAULT_REEL_SRC = REPO / "reels" / "rani-lakshmibai" / "src"
TEMPLATE_NAMES = ("hero_entry", "court", "vigil", "confrontation", "muster", "battle", "journey", "legacy")  # all eight (journey: SceneJourney.tsx)

INDEX_HTML = """<!doctype html>
<html lang="hi"><head><meta charset="UTF-8"/><meta name="viewport" content="width=1080, height=1920"/>
<script src="assets/gsap.min.js"></script>
<style>%(fonts)s
*{margin:0;padding:0;box-sizing:border-box}html,body{width:1080px;height:1920px;overflow:hidden;background:#000}
#root{position:relative;width:1080px;height:1920px;overflow:hidden}#stage{position:absolute;inset:0}</style></head>
<body>
<div id="root" class="clip" data-composition-id="kahani" data-start="0" data-duration="%(duration).3f" data-width="1080" data-height="1920" data-fps="%(fps)d">
  <div id="stage" class="clip" data-start="0" data-duration="%(duration).3f" data-track-index="1"></div>
</div>
<script src="assets/scene.js"></script>
<script>
(function () {
  window.__timelines = window.__timelines || {};
  var proxy = { t: 0 };
  var tl = gsap.timeline({ paused: true });
  tl.to(proxy, { t: %(duration).3f, duration: %(duration).3f, ease: "none", onUpdate: function () { window.kahaniDraw(proxy.t); } }, 0);
  window.__timelines["kahani"] = tl;
  tl.seek(0);
})();
</script></body></html>
"""


# Visual traits per known character id: the schema has no field for them yet (T5 is Codex's), so they are keyed by the sheet's id.
TRAITS = {"hanuman": ["vanara", "tail", "mace", "crown"], "rama": ["crown"], "lakshmana": ["crown"], "ram": ["crown"], "laxman": ["crown"]}


def uses_stage(plan) -> bool:
    """The bespoke Rani templates only know a queen; a plan without one is drawn on the generic cast-driven stage."""
    return not any(c.rig == "queen" for c in plan.characters)


def reel_timeline(render, *, overlap_frames: int = 10) -> dict:
    """The JSON ``timeline.tsx`` imports: frames per scene (``from``/``to``) and every word with its seconds, highlight and scene (1-based)."""
    fps = render.fps
    scenes = []
    for timing in render.scenes:
        start = round(timing.start * fps)
        end = round(timing.end * fps) if timing.index < len(render.scenes) - 1 else round(render.duration * fps)
        plan_scene = render.plan.scenes[timing.index]
        scenes.append({"id": timing.index + 1, "name": "stage" if uses_stage(render.plan) else plan_scene.template, "tpl": plan_scene.template,
                       "tod": plan_scene.setting.time_of_day, "place": plan_scene.setting.place, "props": list(plan_scene.props),
                       "cast": [{"id": m.character_id, "rig": next(c.rig for c in render.plan.characters if c.id == m.character_id), "position": m.position,
                                 "expression": m.expression, "pose": m.pose} for m in plan_scene.cast],
                       "from": start, "to": end,
                       "voiceStart": round(timing.voice_start, 3), "voiceEnd": round(timing.voice_end, 3)})
    words = [{"word": w.word, "start": round(w.start, 3), "end": round(w.end, 3), "hl": w.hl, "scene": w.scene + 1}
             for chunk in render.chunks for w in chunk.words]
    characters = [{"id": c.id, "rig": c.rig, "display_name": c.display_name, "traits": TRAITS.get(c.id, []), "palette": c.palette.model_dump()} for c in render.plan.characters]
    return {"fps": fps, "totalFrames": round(render.duration * fps), "overlap": overlap_frames, "scenes": scenes, "words": words, "characters": characters}


def reel_beats(plan) -> dict[str, list[dict]]:
    """scene number -> the plan's beats (``at_word``, ``action``, optional ``text``)."""
    out = {str(i + 1): [b.model_dump(exclude_none=True) for b in scene.beats] for i, scene in enumerate(plan.scenes)}
    for i, scene in enumerate(plan.scenes):
        if scene.place_label:  # the scene's on-screen title/label, read by planLabel() in timeline.tsx
            out[str(i + 1)].append({"at_word": "", "action": "scene_label", "text": scene.place_label})
    return out


def unsupported_templates(plan) -> list[str]:
    return sorted({scene.template for scene in plan.scenes} - set(TEMPLATE_NAMES))


@dataclass
class HyperFramesRenderer:
    hyperframes_bin: str = "hyperframes"
    node_path: str = ""                      # directory holding esbuild, react, react-dom
    reel_src: Path = DEFAULT_REEL_SRC
    quality: str = "draft"
    timeout: float | None = None            # None: the operator's Settings value (kahani.render_timeout_seconds)
    keep_project: Path | None = None
    cancelled: Callable[[], bool] = lambda: False
    env: dict[str, str] = field(default_factory=dict)

    def effective_timeout(self) -> float:
        if self.timeout is not None:
            return self.timeout
        from tubeforge.core import runtime_settings

        return float(runtime_settings.shared().value("kahani.render_timeout_seconds", 1800))

    def __call__(self, render, silent_video: Path) -> None:
        missing = unsupported_templates(render.plan)
        if missing:
            raise cli.HyperFramesError(f"templates not available yet: {missing}")
        project = self.keep_project or silent_video.parent / "hf-project"
        if project.exists():
            shutil.rmtree(project)
        (project / "assets" / "fonts").mkdir(parents=True)
        data = project / "data"
        data.mkdir()
        (data / "timeline.json").write_text(json.dumps(reel_timeline(render), ensure_ascii=False), encoding="utf-8")
        (data / "beats.json").write_text(json.dumps(reel_beats(render.plan), ensure_ascii=False), encoding="utf-8")
        shutil.copy(ASSETS / "gsap.min.js", project / "assets" / "gsap.min.js")
        for name in captions.FONT_FILES.values():
            shutil.copy(captions.FONT_DIR / name, project / "assets" / "fonts" / name)
        env = {**os.environ, "ENTRY": "reel-entry.tsx", "NODE_PATH": self.node_path, "ESBUILD_PATH": str(Path(self.node_path) / "esbuild"), **self.env}
        build = subprocess.run(["node", str(SPIKE / "build.mjs"), str(self.reel_src), str(data / "timeline.json"), str(project / "assets" / "scene.js"),
                                str(data / "beats.json")], capture_output=True, text=True, env=env, check=False, timeout=300)
        if build.returncode:
            raise cli.HyperFramesError(f"esbuild bundle failed: {build.stderr.strip()[-400:]}")
        fonts = "\n".join(f"@font-face{{font-family:'{captions.FONT_FAMILY}';font-weight:{w};src:url('assets/fonts/{n}') format('truetype');}}"
                          for w, n in captions.FONT_FILES.items())
        (project / "index.html").write_text(INDEX_HTML % {"fonts": fonts, "duration": render.duration, "fps": render.fps}, encoding="utf-8")
        (project / "hyperframes.json").write_text(json.dumps({
            "$schema": "https://hyperframes.heygen.com/schema/hyperframes.json",
            "paths": {"blocks": "compositions", "components": "compositions/components", "assets": "assets"},
            "media": {"autoProxy": False}}, indent=2), encoding="utf-8")
        try:
            cli.check(project, hyperframes_bin=self.hyperframes_bin, timeout=self.effective_timeout(), extra_env=self.env, cancelled=self.cancelled)  # a 50 s composition takes longer than the 300 s a one-scene spike needs
        finally:
            subprocess.run(["pkill", "-f", "hyperframes/dist/warmCheck"], check=False)  # `check` leaves a warm-check helper and Chrome for 5 min
        cli.render(project, silent_video, quality=self.quality, hyperframes_bin=self.hyperframes_bin, timeout=self.effective_timeout(), workers=1,
                   extra_env=self.env, cancelled=self.cancelled)
        if self.keep_project is None:
            shutil.rmtree(project, ignore_errors=True)
