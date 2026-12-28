# Documentation

Start with the [project README](../readme.md). Current operational guides are linked below; plans and evidence describe their stated point in time and may not reflect the current release.

- [New here with an AI agent: start prompt and map](AGENT_START.md)
- [Make videos from your phone (one-time setup)](phone-agent-setup.md)
- [Set up and operate TubeForge](SETUP.md)
- [Architecture overview and diagrams](ARCHITECTURE.md)
- [GCP and Terraform architecture](../deploy/gcp/ARCHITECTURE.md), [render VM setup](../deploy/gcp/README.md), [GPU: when, cost, how to enable](../deploy/gcp/GPU.md)
- [Video Creation Guide (CLI, Dashboard & Google AI Pro workflow)](VIDEO_CREATION_GUIDE.md)
- [Archived historical plans, preflights & handoffs](archive/)
- [Runner deployment and integrations](architecture-integrations.md)
- [Licensing and attribution](licensing.md) and [moving to another machine](migration-notes.md)
- [Content skills contract](content-skills-contract.md)
- [Developer scripts](../scripts/README.md)
- [Shared agent skills](../agent-kit/README.md)
- [Code map and graph](code-graph/CODE_MAP.md)
- [Cut-out renderer, cast library, picture checks, art catalogue and the writer contract](cutout-renderer.md) and [pose-sheet prompts](cutout-sheet-prompts.md)
- [Mahabharata Day 1: scripts, scores, v1 vs v2, how the next episode is queued](mahabharata-day1/README.md)
- [Codex runner as a user service, no sudo](deploy/codex-runner-user.md) and [the root-owned system runner](deploy/codex-runner-runtime.md)
- [Word stress for the narrator](voice-emphasis.md) and [Google voice connector and choice](google-voice.md)
- [Virality research for story scripts](virality-research.md)
- [tts-connectors.md](tts-connectors.md) — Google Chirp 3 HD and ElevenLabs narration: env vars, caps, `scripts/tts_check.py`, `scripts/tts_lines.py`
- [asset-library.md](asset-library.md) — image catalogue, `scripts/asset_catalog.py` and the Images page
- [caption-sync.md](caption-sync.md) — Illustrated captions timed from aligned narration, `scripts/caption_sync_check.py`
- [data-protection.md](data-protection.md) — what lives in `data/` and `scripts/safe_clean.py`
- [testing-layout.md](testing-layout.md) — where tests and experiments go, how to run one

- [Reference-video intake operator workflow](operations/reference-intake.md) and [LF1 acceptance evidence](long-form-lf1-review.md) — real metadata/caption intake, supplied transcript fallback and immutable review; video generation remains a later phase
- [Importing finished videos into Generations](importing-videos.md) — `scripts/import_videos.py` manifest tool, read-only entries, backup, undo
- [Long-form and reference-video implementation plan](long-form-reference-video-plan.md) — 10–15 minute production, original link-based adaptations, usage budgets and Codex/Claude task ownership (planned capability)
- [Long-form core task interfaces and acceptance](archive/long-form-next-ten-core-tasks.md) — reference/usage/context/chapter contracts and local evidence for the next ten Codex tasks
- [Long-form editorial proposal](long-form-editorial-proposal.md) and [LF0 local acceptance evidence](archive/long-form-lf0-acceptance.md) — story/packaging/prompt policy, frozen examples and next intake boundary
- [HANDOFF.md](HANDOFF.md) — current focus, open items, next command and gotchas shared by the agents (≤ 60 lines)
- [publishing-api-contracts.md](publishing-api-contracts.md) — cross-post, scheduling and Instagram container contracts (moved out of HANDOFF)
- [ai-dev-playbook.md](ai-dev-playbook.md) — good and bad practices for AI-driven development, with starter templates for new projects
- [../design/DESIGN.md](../design/DESIGN.md) — dashboard design system: tokens, component recipes, workflows for changing the UI; living guide in `design/guide.html`
- [clips.md](clips.md) — the Clips page and clip jobs: how they work, limits, worker modes, what is deferred
- [operations/logging.md](operations/logging.md) — rotating JSON application logs: files, fields, retention, redaction
- [operations/api-workflow.md](operations/api-workflow.md) — reviewing and approving a job through the API
- [operations/platform-integrations.md](operations/platform-integrations.md) — YouTube, Meta and other platform setup
- [script-naturalness-plan.md](script-naturalness-plan.md) — plan to make scripts less robotic (review of three outside repos, mapped review points, phases P0–P4)
- [publishing-plan.md](publishing-plan.md) — YouTube + Instagram upload pipeline: operator credentials, phases P1–P5, Claude/Codex split
- [batch-plans.md](batch-plans.md) — batch plans: import, queue, day review, staged export, overnight schedule
- [deploy/](deploy) — systemd units and runtime notes for the Codex and Claude script runners; `scripts/restart_stack.sh` restarts the whole stack
- [SHORT_FORM_VIDEO_RULEBOOK.md](SHORT_FORM_VIDEO_RULEBOOK.md) — the video quality standard every render is judged against
- [../SECURITY.md](../SECURITY.md) — secrets handling, scanning, reporting

- [Before-upload channel safety checklist](channel-safety-checklist.md)

- [Video direction review](archive/video-direction-review.md) — advisory scene/channel context and local benchmark evidence

- [Series production (work in progress)](series-production.md)
- [Tech Short from a long video](tech-short.md) — Chirp 3 HD voice (Cloud TTS, not Gemini), Codex accent art, Chromium scenes, Generations import
- [Build a social carousel offline](carousel.md) — ProtoTech PNG decks, captions and manual posting bundles
- [New series episode runbook](series-new-episode-runbook.md)

- [Hindi Ramayan long-form script](epics-history/hindi-ramayan/script-hi.md) — 20-min devotional script; [research](epics-history/hindi-ramayan/research.md), [reference-video learnings](epics-history/hindi-ramayan/video-learnings.md)

- [Hindi long-form worked example (Ramayan)](longform-hindi-ramayan.md) — recipe: script.txt + images.json to plan, Chirp 3 HD, Codex sheets, render, import
- [Long-form animation styles study](../examples/longform_styles/README.md) — three samples, reference analysis, render cost and a scene-kit recommendation
- [Video intake questionnaire](video-intake.md) — the pre-filled questions asked before every video request (hook, defaults, how to edit)
