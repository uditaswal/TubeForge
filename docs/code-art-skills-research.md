# Code-drawn illustration skills — 1 December 2026

Status: VERIFIED for research, installation and local SVG helper execution. Scope: research and install focused illustration guidance into the existing shared agent kit on chore/shared-agent-skills. No video/image generation, software-GL rendering, production dependency changes or dev merge.

## Phases

1. Review candidates. Outcome: a small selection suited to editable devotional illustration, coherent composition and controlled brushwork. Acceptance: inspect actual skill bodies/resources and dependency requirements; record pins, reasons and exclusions. Evidence: this document and upstream-sources.json.
2. Install and verify. Outcome: the same new sources discoverable by Claude Code and Codex. Acceptance: manifest/metadata checks, focused installer tests, local link parity, and an offline static-SVG helper smoke check. Evidence: local command logs and catalogue. Creative quality is unverified until a separately requested drawing is actually produced and inspected.
3. Publish the shared sources to the already authorized feature branch. Acceptance: commit hooks and matching remote SHA. No dev merge.

## Candidate review

- syi0808/svg-skills: illustration-plan, vector-illustration and image-to-svg. Plan semantic parts, use editable paths/IDs and inspect rendered output; default routes require no image-generation API or GPU. Includes local validation/render helpers. Suitable for constructing a reusable character and converting an operator-supplied reference into editable artwork.
- digster/p5-brush: practical painting guidance on focal contrast, warm/cool lighting, hard/soft edges, restrained detail and transparent glazing. More directly addresses the washed-out trial than generic motion/UI skills. Its p5.js API examples need version checking against our standalone p5.brush 3.3.2 example; installation does not grant software-GL render permission.
- anthropics/skills algorithmic-art: seeded p5.js experimentation, useful for atmospheric backgrounds and organic effects. Does not teach detailed devotional anatomy; use as a supporting skill, not a character-quality guarantee.
- progen/p5-brush-skill: overlapping p5.brush API guidance using p5.js 2.x and p5.brush v2. Prefer the more extensive art-direction guidance above; avoid duplicate trigger names.
- rig-c/core: interesting 2D skeletal rigging but introduces a separate Spine-format compiler/runtime. Defer while TubeForge already uses HyperFrames/GSAP; skill installation should not create a second production engine.
- hand-drawn-video: Windows/macOS GPU-oriented p5.brush/HyperFrames workflow. Defer on this Debian host; per-frame repainting also conflicts with our CPU-saving objective.
- Manim collections: strong for diagrams/math instruction, less directly useful for the requested devotional character illustration. Defer the extra rendering stack.

Existing canvas-design, claude-drawing-skill, Maestro and GSAP skills stay installed. Avoid adding more generic UI animation copies. The intended route is illustration-plan → vector-illustration → real rendered still review; use p5-brush selectively for texture, then existing GSAP skills for future articulated motion.

## Sources reviewed

- https://github.com/syi0808/svg-skills — commit 61265b82d7800728a0c6521eb4cd89bc2b9451c2; all three skill bodies, bundled references and local validation/render scripts reviewed.
- https://github.com/digster/p5-brush — commit 6339918228b989a223b97d72c459407ac392ee19; painting principles, API/version assumptions and both REFERENCE.md / UTILITIES.md companions retained.
- https://github.com/anthropics/skills/tree/e4bb5d960d87126ff3b3a8af1a104b7db67560ba/skills/algorithmic-art — complete skill/templates/licence retained.
- https://github.com/progen/p5-brush-skill — reviewed overlap/version caveat; not installed.
- https://github.com/rig-c/core — reviewed separate rig compiler/runtime requirement; not installed.
- https://github.com/ouerf-man/hand-drawn-video — reviewed platform/GPU requirements; not installed.
- https://github.com/awesome-skills/manim-skill — reviewed mathematical-animation focus; not installed.

## Verified evidence and boundaries

- Added five entrypoints; catalogue now has 122 skills + one shared resource bundle. Upstream commits are pinned; MIT/Apache notices retained. The p5-brush header moves two Claude-specific fields under portable metadata; body and companion files remain intact.
- Five new metadata definitions passed the system skill validator. `python3 agent-kit/tools/install.py --check`: 123 indexed entries verified. Required local Markdown resource links resolve.
- `scripts/with_disk_tmp.sh python3 -m unittest discover -s agent-kit/tests -v`: 8 passed in 0.068 seconds. The TubeForge suite was not run.
- `python3 agent-kit/tools/install.py --agent codex --agent claude --project-claude`: all five new skills linked; exact Claude/Codex source parity checked. Existing skills preserved. Logs: data/tmp/code-art-skills/install.json and integrity.log.
- Isolated `.venv-code-art` uses Python 3.11, independently of TubeForge's application interpreter; locked preview dependencies are in agent-kit/runtime/svg-preview-requirements.txt. CairoSVG 2.9.1 and Pillow 13.0.0 installed; no application dependencies changed.
- `scripts/with_disk_tmp.sh .venv-code-art/bin/python agent-kit/skills/vector-illustration/scripts/validate_svg.py data/tmp/code-art-skills/smoke.svg`: valid, zero errors/warnings.
- Same interpreter with `render_svg.py ... --output data/tmp/code-art-skills/smoke.png --width 480`: successful CairoSVG 480×320 output. Actually inspected the fixture: curved silhouette, warm gradient and dark stroke visible without clipping. This verifies helpers, not devotional illustration quality.
- No browser, service or watcher started; no WebGL/model/video/paid API calls. Existing one-time p5.brush permission is not extended. No production prompt/wheel/pipeline change; no dev merge.

Next: use illustration-plan and vector-illustration to establish one much stronger devotional still before any animation. Inspect silhouette, anatomy, facial expression, mukut, tilak and supporting hand at intended size; use p5.brush texture only after those pass. Future movement uses existing GSAP/HyperFrames. These skills improve the process; artistic success still requires a new artifact and actual review.
