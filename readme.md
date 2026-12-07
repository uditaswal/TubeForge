# TubeForge

TubeForge is a self-hosted AI-assisted video production and content management workspace for creating, reviewing and organizing Shorts and clips. Creator Studio combines a job queue, local media processing, scheduling and optional platform integrations. It is designed for modest Linux hosts as well as larger machines: rendering and local models have workload-dependent memory and storage requirements, and no minimum hardware certification is claimed.

A typical Short starts with a brief, moves through script review and preview approval, and produces a final video for review. The Clips workflow finds candidate moments in a longer source and renders vertical clips. Publication requires separate review and approval. Kahani production needs the updated worker image plus a local multilingual Whisper model; when a Kahani script is available for review, open it from the job card before approving. Its narration is read-only in this review, and approval applies to the exact script shown. If source verification was turned off for that job, Day review treats the operator’s material as the evidence and does not claim an originality check was performed; the audio-license and exact-video checks still apply.

## Creator Studio

The screenshots below show an isolated demo with sample accounts and publishing data.

![Publishing workspace with sample data](docs/images/publishing-demo.png)

The review screen can prepare a destination draft from an approved video.

![Prepare a publishing draft with a sample account](docs/images/prepare-draft-demo.png)

The Studio start page, from the same isolated demo (no accounts or publishing data):

![Studio start page](docs/images/studio-demo.png)

## What you can do

- Create 30–120 second Shorts with local narration, captions, visuals and audio.
- Turn supported long videos into clips with transcript-based selection and vertical framing.
- Manage topics, schedules, batch plans and review stages in Creator Studio.
- Prepare reviewed publishing drafts and schedule eligible private YouTube deliveries.
- Inspect job state, stage timings and stored application logs.

The YouTube delivery path has fake-service test coverage and has not yet been verified with a live upload. Instagram account connection is implemented, while Instagram publishing remains disabled pending delivery adapter and confirmation-gate integration. Live account connections require platform configuration.

## Requirements

- Linux host with Docker Engine and the Docker Compose plugin, plus enough disk space for images, models and generated video.
- An interactive terminal for creating the dashboard administrator.
- A Piper voice model and its matching configuration file in `models/`. The default production configuration expects `en_US-lessac-medium.onnx` and `en_US-lessac-medium.onnx.json`. Obtain both from the [Piper voice repository](https://huggingface.co/rhasspy/piper-voices/tree/main/en/en_US/lessac/medium).
- For script generation, a separately configured and authenticated Codex or Claude host runner. The containers do not include the operator's CLI login. See [runner deployment](docs/deploy/codex-runner-runtime.md) and [Claude runner service](docs/deploy/tubeforge-claude-runner.service).
- Optional features may need additional local voice and alignment models. Paths and provider settings are in [production configuration](config/production.yaml).

## Get started

Run these commands on the machine that will host TubeForge:

```bash
git clone https://github.com/uditaswal/TubeForge.git
cd TubeForge
mkdir -p data models
cp .env.example .env
chmod 600 .env
```

Place the Piper model and its `.onnx.json` file in `models/`. Edit `.env` for any integrations you intend to use. The sample Pixabay value is a placeholder and should be replaced with a valid key or left empty.

Build the image and start the services:

```bash
docker compose build
docker compose up -d web worker scheduler publisher-worker
docker compose ps
```

Compose runs the database migration and starts the Piper service as dependencies. Wait for Piper to become healthy and the web service to start. Create an administrator and enter a password at the prompt:

```bash
docker compose exec web python -m tubeforge.cli create-admin --username your-name
```

Open <http://127.0.0.1:62065> and sign in. The dashboard binds to the host loopback interface. If the server is remote, open a tunnel on your own computer and keep it running:

```bash
ssh -N -L 62065:127.0.0.1:62065 your-server
```

Then open the same dashboard address on your computer. Configure and start a host runner before submitting a script generation job. The Docker dashboard can be used to inspect jobs and settings independently of runner setup.

## Creator Studio workflow

Reference bundles can be imported with `tubeforge import-reference --folder <directory> --title <title>` after upgrading the selected database. They appear in Generations as read-only references; only files listed in the bundle’s `SHA256SUMS` are verified against the supplied manifest. The command uses the configured database and artifact root.

1. Create a generation from a topic and brief, or queue work through a batch plan or schedule. Batch plans route the Hindi Kahani profile through the existing pipeline registry and require its local worker dependencies; see [batch plans](docs/batch-plans.md).
2. Review the generated script and approve the exact version you want to render.
3. Review the preview, approve it, and inspect the final video and quality checks.
4. For a clip, review each selected moment and approve the exact clip before preparing a publishing draft.
5. Connect an eligible destination, review the draft and separately approve the exact post before delivery.

Clipping, upload preparation and scheduling have different provider and account requirements. See [Clips](docs/clips.md), [batch plans](docs/batch-plans.md), and [platform integrations](docs/operations/platform-integrations.md).

Clip delivery requires a clip-specific rights/disclosure review and a verified clip QA report. Open the Clips job’s “Review clip rights and disclosure” section after creating its Publishing thumbnail. Check the evidence, then explicitly approve the video, thumbnail and declaration. The worker now measures clip QA, replacing legacy placeholder reports when it reaches quality review. Real three-clip Docker acceptance remains pending; see the migration plan. Identical video bytes registered to another job are rejected so that a job cannot inherit another job’s rights review. See the [migration plan](docs/peakcut-adoption-plan.md).

A small watermark can be added to a video while you create it in Studio ("Watermark", off by default). The text defaults to your channel name, and you choose the font, colour, boldness, size, strength, italics and place (nine positions or moving corners), with a preview of the areas the phone apps cover. It applies to Story, Kahani and Docu videos ([details](docs/watermark.md)).

Music catalogue uploads accept tracks without licence details; unknown rights are displayed as not recorded. Supplying details remains optional. The operator is responsible for use of supplied recordings.
Batch music selection delegates mood/ranking metadata to the existing shared music library and uses only tracks registered in the publishing catalogue. Missing library metadata leaves the pipeline default. Standard and Kahani requests retain explicit track choices for retries. Kahani freezes the selected catalogue checksum before script generation and refuses a changed or missing file; “no music” stays silent and the unset choice uses the existing synthesized default. This adapter is implemented; real local artifact acceptance is recorded in `docs/storyline-autopilot-acceptance.md`. The supplied tracks have filename-inferred tags that have not been listening-reviewed; the operator reports permission from Star Plus. The local music files and catalogue are specific to the checkout mounted by the running stack.

## Accounts and publishing

For YouTube, create a Google Cloud OAuth client, enable YouTube Data API v3 in the same project, configure the callback and add test users when the app is in testing mode. Set the Google OAuth values and account encryption key in `.env`. The account encryption key must be retained to read saved credentials. Complete Google consent and confirm the exact channel in Studio.

Instagram requires a Meta app configured for Instagram Login, a Professional account, the required permissions and a browser-reachable HTTPS callback. Account connection and Instagram publishing are separate stages. The current publishing worker does not enable Instagram delivery. See [platform integrations](docs/operations/platform-integrations.md) for details and current limitations.

## Image library

Every AI-generated, downloaded stock or uploaded image is saved once in a catalogue (by SHA-256, with prompt, provider, licence, creator, tags and where it was used), so a picture that already exists is reused instead of paid for again. The dashboard's **Images** page (`/library/images`) is a read-only browser over it; `scripts/asset_catalog.py` imports and queries it from the command line. The Illustrated stills generator (`scripts/illustrated_stills.py`) checks the catalogue by prompt before it generates; other generators are not wired yet. See [image library](docs/asset-library.md).

![Images page with the detail dialog open (sample images and prompts)](docs/images/library-images-demo.png)

On a phone-width screen the grid stays two columns wide:

![Images page at phone width](docs/images/library-images-demo-mobile.png)

## Narration connectors (optional, paid)

Besides the local Kokoro and Piper voices, two cloud voices are available, both off unless called and both capped per month on `/settings` (cached repeats are free and not counted):

- **Google Chirp 3 HD** (default voice `hi-IN-Chirp3-HD-Enceladus`): put `GOOGLE_TTS_API_KEY` in `.env`; the Text-to-Speech API must be enabled for its project.
- **ElevenLabs** (voice `Viraj`, model `Eleven v4`): put `ELEVENLABS_API_KEY` in `.env`. On the free plan library voices are refused over the API (HTTP 402) and a key without `user_read`/`models_read` cannot list quota or models.

```bash
python scripts/tts_check.py --google        # free GET-only check; never prints a key (--elevenlabs for the other)
python scripts/tts_lines.py --provider google --script script.json --out DIR --lines 1 2   # billed unless cached
```

The Google and ElevenLabs rows on the Settings page, as shown in the demo:

![Voice rows on the Settings page](docs/images/settings-voice-demo.png)

Details, request shapes and every variable: [narration connectors](docs/tts-connectors.md).

## Caption sync

Illustrated Cuts times each caption phrase from the aligned narration words (shared local Whisper stage) instead of a character-count split; phrases without a measured word fall back to an estimate and are logged. `scripts/caption_sync_check.py` prints the schedule for a rendered voice file and timeline. See [caption sync](docs/caption-sync.md).

## Protecting `data/`

`data/` holds the database, backups, caches of paid calls, stored art, proofs and supplied music, and in a worktree it is a symlink to the main checkout. Never delete through it by hand: `scripts/safe_clean.py` deletes scratch paths only (under `$HOME/tmp`, `data/tmp`, `data/scratch`), is a dry run unless you pass `--yes`, and refuses protected folders and symlinks. See [data protection](docs/data-protection.md) and [testing layout](docs/testing-layout.md).

## Scripts

Developer and operator tools (stack control, runners, renders, checks, catalogue, TTS, cleanup) are indexed with their inputs and an example command in [scripts/README.md](scripts/README.md). To regenerate the demo screenshots above against a throwaway database, run `PYTHONPATH=src python scripts/readme_screenshots.py`.

## Logs and troubleshooting

Application logs are stored in `data/logs/`. The web service records dashboard and account connection activity, the worker records pipeline activity, and the scheduler, publisher and Claude runner each have their own logs.

```bash
docker compose ps -a
curl -fsS http://127.0.0.1:62065/healthz
tail -n 100 data/logs/web.log
tail -n 100 data/logs/worker.log
docker compose logs --tail=100 web
```

Logs rotate at 10 MiB by default, with rotated files retained for five days. `TUBEFORGE_LOG_DIR`, `TUBEFORGE_LOG_MAX_MB`, `TUBEFORGE_LOG_RETENTION_DAYS` and `TUBEFORGE_LOG_LEVEL` configure each process. Job events are stored in `data/tubeforge.db`. Clip jobs also keep timings, progress and decision records under `data/artifacts/<job-id>/clip-work/`. See [logging](docs/operations/logging.md).

If the dashboard cannot be reached, check Docker, `docker compose ps -a`, the server-side health check and the SSH tunnel in that order. If Piper is unhealthy, check the model and sidecar paths. If Google reports that its API is not configured, enable YouTube Data API v3 in the project that owns the OAuth client.

## Development

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e '.[dev]'
python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"
python -m alembic upgrade head
python -m pytest
```

Install the optional extras needed for your workload. On hosts with a small RAM-backed `/tmp`, run tests through `scripts/with_disk_tmp.sh`. Configuration is under `config/`, and `TUBEFORGE_CONFIG` selects the configuration file.

## Architecture and integrations

Codex or Claude CLI host runners produce structured scripts and scene plans; the worker validates and renders them locally with shared media stages. Kokoro and Piper provide local speech, and FFmpeg handles media processing. HyperFrames is used by the Kahani rendering path; its React templates use a Remotion compatibility shim. The optional Docu command can request images via Codex CLI or use operator-supplied images. CLI authentication can reuse an operator’s existing setup and avoid embedding a model API key in the application, but provider usage, costs, availability and terms still apply. See [architecture and integrations](docs/architecture.md).

Dashboard passwords are hashed and connected-account credentials are encrypted. Keep `.env` private; agents must not read real secrets. Agent rules alone cannot prevent access by a process running as the same OS user. See [security](SECURITY.md).

## Documentation

| Topic | Guide |
| --- | --- |
| Documentation index | [docs/README.md](docs/README.md) |
| Architecture, AI runners and integrations | [docs/architecture.md](docs/architecture.md) |
| Scripts and operator tools | [scripts/README.md](scripts/README.md) |
| Agent skills and development | [agent-kit/README.md](agent-kit/README.md) |
| Content production contract | [docs/content-skills-contract.md](docs/content-skills-contract.md) |
| Code map for agents | [docs/code-graph/CODE_MAP.md](docs/code-graph/CODE_MAP.md) |
| Clips | [docs/clips.md](docs/clips.md) |
| Batch plans and review | [docs/batch-plans.md](docs/batch-plans.md) |
| Reference video intake | [docs/operations/reference-intake.md](docs/operations/reference-intake.md) |
| Long-form scripts | [docs/operations/long-form-scripts.md](docs/operations/long-form-scripts.md) |
| Account and platform setup | [docs/operations/platform-integrations.md](docs/operations/platform-integrations.md) |
| Settings | [docs/settings.md](docs/settings.md) |
| Narration connectors (Google, ElevenLabs) | [docs/tts-connectors.md](docs/tts-connectors.md) |
| Image library | [docs/asset-library.md](docs/asset-library.md) |
| Caption sync | [docs/caption-sync.md](docs/caption-sync.md) |
| Data protection and testing layout | [docs/data-protection.md](docs/data-protection.md), [docs/testing-layout.md](docs/testing-layout.md) |
| Logging | [docs/operations/logging.md](docs/operations/logging.md) |
| Security | [SECURITY.md](SECURITY.md) |

The application is organised under `src/tubeforge/`, with the dashboard in `api/`, job orchestration in `pipeline/`, workers in `workers/`, and media rendering in `rendering/`. Database migrations are in `migrations/` and automated tests are in `tests/`.

### Series profile extension (review branch)

In **Media tools**, browse the existing music catalogue, upload an audio file and preview tracks or configured narrator voices. The same selectors return to Studio with their selections retained. Series defaults are saved separately in Batch plans.

To add a new Mahabharata series episode end to end (script, voice, stills, render, new-music mix, QA, Generations import) follow the [new-episode runbook](docs/series-new-episode-runbook.md); the repeated steps are scripts (`finish_episode`, `check_stills`, `make_import_manifest`).

See [series profile workflow](docs/storyline-profiles.md) for Studio-connected profiles, episode editing and reviewed publishing deadlines. Integration validation is recorded in [acceptance](docs/storyline-autopilot-acceptance.md).

Media tools → Voice sample pipeline → **Hindi Kahani samples** previews the canonical local Hindi voices. Batch profiles and episode editors load voices for their selected pipeline. Hindi preview needs the local Kokoro models; missing models report an error rather than use an English or paid fallback. Samples are cached by voice, language, model identity and speed.

**Kahani audio and narrator.** Kahani Shorts use the reel audio by default (tight pacing, drone bed, licensed sound effects on the story's beats, a pitch accent on the question word and key words, a closing boom). In Studio, New generation, **Narrator, audio and music**, choose **Audio style**, **Voice source** (local Kokoro or Google) and a **Google voice** per video; batch plans take `audio_delivery:`, `voice_source:` and `google_voice:`. The paid Google voice needs `GOOGLE_TTS_API_KEY` in `.env`; Settings, **Voice: Google (preview)** has a free **Check key** button and a sample player. See [Google voice](docs/google-voice.md), [word stress](docs/voice-emphasis.md) and [batch plans](docs/batch-plans.md).

## Licence

TubeForge-authored code is **source-available** under the [PolyForm Noncommercial License 1.0.0](LICENSE): you may read, run and modify it for
non-commercial purposes (including evaluation and learning). Commercial use, including offering it as a service, needs the author's written
permission. This is not an OSI open-source licence. Bundled third-party code, skills, fonts and media keep their own licences and copyright
holders, which the PolyForm licence does not replace; [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) lists them with their status and
[docs/licensing.md](docs/licensing.md) explains how to add third-party material and keep attribution. Skills whose terms forbid redistribution
(for example Anthropic's computer-use and browser skills) must not be added.
