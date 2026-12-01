# Portable shared agent skills

Status: VERIFIED for local installation and feature-branch publication. Work is isolated on chore/shared-agent-skills, based on dev; no merge into dev is authorized. The operator explicitly authorized pushing this skills branch to GitHub on 1 December.

1. Audit upstream packages and existing user/project skills. Outcome: pinned source inventory, application/library distinctions and dependency notes. Acceptance: all supplied repositories mapped; required sibling resources retained. No production pipeline or rendering changes.
2. Assemble one versioned collection and installer. Outcome: Claude/Codex discover the same skills; future agents can link/export the same sources. Acceptance: integrity, collision/refusal and idempotent installation checks in an isolated home. No removal of existing skills, hooks, credentials or provider-managed packages.
3. Install and publish. Outcome: verified local discovery plus a GitHub feature branch. Acceptance: local links/hash checks, actual lightweight tool smoke tests, commit hooks and remote branch SHA verification. No merge, live uploads, paid calls, model downloads or service restarts.

The canonical TubeForge narration resources remain in .agents/skills; yt-script stays the only production narration authority. Shared third-party guidance remains subordinate to repository rules. Three.js knowledge may be installed; 3D/software-GL rendering remains forbidden on this host.

## Local acceptance — 1 December 2026

- 117 skill entrypoints + one shared Genjutsu resource bundle; all seven requested skill repositories pinned in agent-kit/upstream-sources.json. Core GSAP/Three.js are locked libraries; Openverse uses its public API rather than deploying a second application.
- python agent-kit/tools/install.py --check: all118 indexed entries hash-verified. Codex/Claude metadata validation:117checked, zero failures. Header-only adaptations are recorded.
- scripts/with_disk_tmp.sh python -m unittest discover -s agent-kit/tests -v:8passed/0.042s (shared sources, idempotence, preserved user installs, managed-link upgrade, tampering, path containment and MCP configuration).
- Real installation:34managed links installed/updated,67existing user sources preserved,17canonical project links added. Both user roots resolve to the same source; sibling_jutsu and installed guide present.
- Earshot1.0.0 core/MCP installed in uv's isolated environment; listening/LLM extras and models absent. One thread/offline/writable-cache settings registered in both agents. Both MCP servers initialized; Earshot20tools and Openverse2tools listed; Openverse image search retained licence/source fields. Final read-only tool-call check is recorded in data/tmp/shared-agent-skills/mcp-smoke-final.log.
- GSAP3.15.1 and Three.js0.187.0 installed in an isolated user Node runtime; no production dependencies or rendering pipeline changed.
- Existing skill snapshots omit generated gallery media/cache and six oversized runtime fonts; exact omissions/hashes are in agent-kit/excluded-local-resources.json, existing installs remain intact. Provider-managed system/connectors are not republished.

Published skills commit: af63187ffb7aa2f4a18b0bdfc191281991e0545b; `git ls-remote origin refs/heads/chore/shared-agent-skills` matched exactly. Three p5.brush stills for the accepted Shri Hanuman ji plan are now VERIFIED as draft art studies; see examples/p5-brush-hanuman-ji/README.md and previews/manifest.json. Source, cached-base and output hashes pass; all three compositions and an enlarged face crop were inspected. No animation or production replacement is approved. Next: operator reviews the skills branch and the still-image direction. The operator explicitly approved a bounded one-time software-WebGL exception for those stills only. No video,3Dscene,paid generation,upload or dev merge is authorized.

Additional illustration research/install VERIFIED: five focused skills bring the catalogue to 122 entrypoints + one resource bundle. Both client roots share each new source; eight focused tests pass; CairoSVG helper validation/rendering passed and the test fixture was inspected. Pins, commands, candidate exclusions and creative limitations: docs/code-art-skills-research.md.
