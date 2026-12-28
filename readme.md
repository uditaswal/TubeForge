# TubeForge

TubeForge is a self-hosted Creator Studio that turns briefs and source videos
into Shorts, vertical clips and long-form videos with local rendering and
human approval before delivery.

## What it does

- **Find clips automatically.** TubeForge uses transcript excerpts and available
  signals such as replay peaks, chat activity and timestamped comments to find
  promising moments in a source video. Claude selects standalone candidates
  with a hook and payoff. The local worker cuts and reframes them to 9:16 with
  a face-aware crop, word-synced captions and a hook title. You choose which
  clips to keep and approve. [Clips guide](docs/clips.md)
- **Create from a brief or a link.** Start a narrated Short from a topic and
  brief, or use a public video as a reference for a new script. Studio can
  also start a long-form script from a reference link. Long-form videos use
  separate production recipes and can be imported into Generations for review.
  [Reference intake](docs/operations/reference-intake.md) · [Long-form production](docs/longform-tech.md)
- **Use local or cloud narration.** Kokoro and Piper support local speech and
  previews. Videos intended for upload use Google Chirp 3 HD narration, with
  timing, audio mixing and encoding on the host.
  [Narration setup](docs/SETUP.md#narration-connectors-optional-paid)
- **Build an upload-ready package.** TubeForge assembles the description
  with credits, comma-separated tags you can paste into YouTube, SRT captions,
  a thumbnail and chapter timestamps. Available files depend on the video workflow.
  [Generations files](docs/generation-details.md)
- **Review before publishing.** Inspect scripts, previews and final videos.
  Review the exact video and destination in a publishing draft, then approve
  delivery separately. Eligible private YouTube deliveries can be scheduled.
  [Publishing workflow](docs/operations/api-workflow.md)
- **Plan series and batches.** Queue episodes in order, reuse series defaults
  for voice and music, and review a day’s output together.
  [Batch plans](docs/batch-plans.md) · [Series profiles](docs/storyline-profiles.md)
- **Quizzes, carousels and end screens.** Long-form videos get validated YouTube quiz drafts timed from the narration,
  a 10-second end card with room for subscribe and recommended videos, and a matching social carousel (4:5 and 1:1 slides with
  per-platform captions) that links the long video and its Short. Quizzes and carousels are posted by hand: the platforms offer no
  upload API for them. [Quizzes](docs/youtube-quizzes-research.md) · [Carousels](docs/carousel.md)

**Status.** The Clips dev release and the Laravel long-form example are
**VERIFIED**. Quiz drafts and carousels are **IMPLEMENTED** (nothing has been entered or posted yet). Long-form animation remains experimental, fresh live recording
acceptance is pending, and a live YouTube upload has yet to be verified.
[Current handoff](docs/HANDOFF.md)

## Two ways to work

- **In the browser:** the Creator Studio dashboard (below).
- **With an AI agent** (Claude Code, Codex) in this folder: ask for a video in plain words; the agent follows the
  repository's rules, asks before anything paid, and puts the result in Generations. New here? Paste the prompt in
  [docs/AGENT_START.md](docs/AGENT_START.md).
- **From your phone:** set the machine up once with `scripts/setup_phone_agent.sh`, then ask from the Claude app
  ([docs/phone-agent-setup.md](docs/phone-agent-setup.md)).

Uploads go up unlisted. In **Settings** you choose how they become public: only with your password (default), or
automatically 24 hours later, in which case reviewing them in that time is up to you.

## Creator Studio

The screenshots show an isolated demo with synthetic fixture data.

### Start a generation

Paste a source link to choose between clipping it, writing a reference Short,
or starting a long-form script.

![Studio start page with link intake and the generation queue](docs/images/studio-demo.png)

### Prepare a publishing draft

Day review lets you choose destinations and preview the suggested post details
for an approved video.

![Day review showing the destination picker for a publishing draft](docs/images/prepare-draft-demo.png)

### Review publishing activity

Publishing brings the video, upload metadata, destination readiness and
delivery activity into one workspace.

![Publishing workspace with sample destination and delivery activity](docs/images/publishing-demo.png)

## Architecture

The dashboard queues work in SQLite. Workers validate script plans from Codex
or Claude and produce videos locally. Clips share the queue and use their own
transcript-based selection and rendering path. A separate publisher worker
handles approved deliveries.

[![TubeForge architecture showing the job queue, video and Clips paths, review and publisher worker](docs/images/architecture.svg)](docs/ARCHITECTURE.md)

[Architecture guide and Mermaid flowchart](docs/ARCHITECTURE.md)

## Quick start

On a Linux host with Docker Compose, clone the repo and create a private
configuration file.

```bash
git clone https://github.com/uditaswal/TubeForge.git
cd TubeForge
install -m 600 .env.example .env
```

Follow the [setup guide](docs/SETUP.md) to install the voice model, start the
services, create an administrator and configure a host runner.

## Documentation

- [Video Creation Guide (CLI, Dashboard & Google AI Pro workflow)](docs/VIDEO_CREATION_GUIDE.md) — create, validate, render, QA and import videos from the CLI (`scripts/video_cli.py` / `python -m tubeforge.cli video`) or the dashboard using the same production spine.
- [Documentation index](docs/README.md) for operator workflows, integrations
  and developer guides.

## Licence

TubeForge-authored code is source-available under the
[PolyForm Noncommercial License 1.0.0](LICENSE). You may read, run and modify it
for non-commercial purposes, including evaluation and learning. Commercial use,
including offering TubeForge as a service, requires the author’s written
permission. PolyForm Noncommercial is outside the OSI open-source licences.

Bundled third-party code, skills, fonts and media retain their own licences and
copyright holders. Keep attribution and exclude skills whose terms forbid
redistribution, including Anthropic’s computer-use and browser skills.
[Third-party notices](THIRD_PARTY_NOTICES.md) · [Licensing guide](docs/licensing.md)
