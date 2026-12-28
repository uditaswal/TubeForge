# Settings (runtime values you can change yourself)

Open **Settings** in the Studio sidebar (`/settings`). Each value shows its default, whether you changed it,
and who changed it last; **Save** applies it to the next job (no restart), **Reset to default** removes your
override. Every change is listed under "Recent changes". Values are kept in `data/config/runtime-settings.json`,
shared by the web server and the worker. API: `GET /api/runtime-settings`, `PUT` and `DELETE`
`/api/runtime-settings/{key}` (signed in, with the CSRF token like every other write).

| Setting | Default | What it does |
|---|---|---|
| `prompt.max_chars_claude` | `pipeline.claude.max_prompt_chars` | Largest assembled Claude writer prompt. The Claude runner has its own ceiling (90000 unless `TUBEFORGE_CLAUDE_MAX_PROMPT_CHARS` says otherwise), so higher values are clamped to it. |
| `prompt.max_chars_codex` | `pipeline.codex.max_prompt_chars` | Same for Codex. |
| `prompt.auto_trim_sources` | on | While a request is built, shorten the longest source excerpts (at a sentence end, longest first) so the prompt fits. Off: a too-large brief is refused with the numbers instead. |
| `prompt.min_chars_per_source` | 1500 | Trimming never goes below this per source; if it still does not fit the brief is refused. |
| `prompt.margin_chars` | 2500 | Room left under the ceiling for the repair and editor passes. |
| `script.require_verified_sources` | on | Off: your notes/script/reference are the evidence; no web research, no source-card checks, and the writer is told not to refuse for thin sources. You vouch for the facts. |
| `script.exact_by_default` | off | Treat every script you provide as exact (see "Exact script" in `docs/batch-plans.md`): wording forced in, writing checks skipped, scenes re-cut and length fitted around your wording. |
| `generation.auto_retry_rejected` | on | A script that fails validation is retried by the worker while the source packet still has an attempt left. |
| `clips.max_source_minutes` | `pipeline.source_clips.max_source_duration_seconds` (720 min) | Longest video a clip job reads; a longer video is trimmed to its first stretch instead of refused. |
| `clips.claude_calls_per_day` | `TUBEFORGE_CLAUDE_CLIP_CALLS_PER_DAY` on the runner (12) | Claude calls per day for clip selection and caption-language transformations, inside the shared limit; the runner reads it on every completion and read-only clip budget inspection. Raising it does not reset usage or raise the shared call/spend caps. |
| `clips.max_download_gb` | `pipeline.source_clips.max_download_bytes` (6 GB) | Largest download for one clip job. |
| `reference.use_transcript_as_script` | off | Preparing a Short from a reference starts with the transcript used exactly as the script (otherwise fresh AI narration); changeable per Short. |
| `clips.max_clip_seconds` | `pipeline.source_clips.max_clip_seconds` (60) | No clip is cut longer than this. |
| `clips.engaging_only` | `pipeline.source_clips.engaging_only` (on) | Transcribe only the busiest parts of a long video. |
| `live_clips.buffer_minutes` | built-in 10 | Rolling buffer per live recording. |
| `live_clips.max_buffer_gb` | built-in 4 | Hard disk cap for one recording's buffer. |
| `live_clips.segment_seconds` | built-in 4 | Segment length of a new recording. |
| `live_clips.max_capture_seconds` | built-in 60 | Longest "Save last N seconds" (never above `clips.max_clip_seconds`). |
| `live_clips.max_recordings` | built-in 1 | Recordings running at once. |
| `live_clips.retention_minutes` | built-in 60 | How long a stopped recording's buffer stays available. |
| `live_clips.min_free_gb` | built-in 5 | Free disk a recording must leave. |
| `live_clips.reconnect_attempts` | built-in 5 | Attempts before a recording is marked failed. |
| `live_clips.lease_seconds` | built-in 15 | How long a dead recorder's recording waits before another takes over. |
| `live_clips.resolve_timeout_seconds` | built-in 60 | Deadline for YouTube/Twitch/Kick media-link extraction; applies to the next resolution without a restart. |
| `live_clips.read_timeout_seconds` | built-in 15 | YouTube HLS read deadline before reconnect; applies to the next connection. |
| `live_clips.poll_seconds` | built-in 60 | How often a monitored channel is checked (seconds) |
| `live_clips.offline_stop_minutes` | built-in 5 | Stop a recording after the stream has been gone for (minutes) |
| `live_clips.auto_min_gap_seconds` | built-in 90 | Automatic moments: minimum gap (seconds) |
| `live_clips.auto_max_per_hour` | built-in 6 | Automatic moments: most per recording per hour |
| `live_clips.moment_before_seconds` | built-in 20 | Automatic moment: seconds before the trigger |
| `live_clips.moment_after_seconds` | built-in 10 | Automatic moment: seconds after the trigger |
| `live_clips.loudness_hold_ms` | built-in 400 | Loudness trigger: how long it must stay loud (ms) |
| `live_clips.analysis_backlog_seconds` | built-in 30 | Analysis counts as delayed after (seconds behind) |
| `live_clips.analysis_budget_seconds` | built-in 20 | Analysis work per check (seconds of media) |
| `live_clips.phrase_window_seconds` | built-in 20 | Spoken phrases: length of audio transcribed at once (seconds) |
| `live_clips.phrase_max_minutes_per_hour` | built-in 20 | Spoken phrases: most audio transcribed per hour (minutes) |
| `live_clips.chat_baseline_seconds` | built-in 120 | Chat trigger: how much earlier chat counts as the baseline (seconds) |
| `live_clips.db_retry_seconds` | built-in 10 | How long a locked database is retried before analysis is reported as delayed. |
| `live_clips.captions` | built-in off | Caption saved moments (local transcription). |
| `clip_uploads.max_gb` | built-in 6 | Largest recording you can upload. |
| `clip_uploads.max_minutes` | `pipeline.source_clips.max_source_duration_seconds` / 60 | Longest recording accepted after upload. |
| `clip_uploads.chunk_mb` | built-in 8 | Size of each uploaded part (smaller resumes sooner). |
| `clip_uploads.session_hours` | built-in 24 | How long an unfinished upload can be resumed before its parts are deleted. |
| `clip_uploads.keep_days` | built-in 7 | How long a stored recording is kept after its clip job is deleted. |
| `clip_uploads.min_free_gb` | built-in 5 | Free disk space an upload must leave. |
| `clip_uploads.finalize_lease_seconds` | built-in 600 | How long one finalizing attempt may run before another request can take over (the first can then no longer change the upload). |
| `clip_exports.max_clips` | built-in 20 | Most clips in one ZIP. |
| `clip_exports.max_mb` | built-in 1000 | Largest ZIP (total MB of the selected clips). |
| `clip_exports.max_concurrent` | built-in 1 | ZIPs prepared at the same time. |
| `clip_exports.keep_minutes` | built-in 30 | How long an unfetched or failed ZIP is kept before it is deleted. |
| `clip_exports.min_free_gb` | built-in 2 | Free scratch disk a ZIP must leave. |
| `clips.signal_windows` / `clips.signal_window_before` / `clips.signal_window_after` | 16 parts, 60 s before, 90 s after | How many busy parts are transcribed and how much is kept around each. |
| `clips.whisper_threads` | 4 | CPU threads for transcription. |
| `clips.max_height` | 1080 | Highest video quality downloaded. |
| `clips.cache_days` | 7 | Days downloaded videos are kept. |
| `clips.analysis_window_max_chars` | 24,000 | Transcript per AI call before neighbouring parts stop sharing a call. |
| `clips.signal_fetch_timeout_seconds` | 90 | Total optional YouTube engagement lookup deadline (10–600 seconds). Expiry stops the lookup and uses audio/spread windows. New jobs snapshot the setting. |
| `clips.inspect_timeout_seconds` | `pipeline.source_clips.timeout_seconds` (45) | Time allowed for the first look-up of a link. |
| `clips.qa_min_seconds` | 3 | Minimum clip duration for delivery QA. Applies at the next quality check. |
| `clips.edit_min_seconds` | 3 | Minimum total edited duration; checked at admission and execution preflight. |
| `clips.edit_max_seconds` | 180 | Maximum total duration across the retained source ranges. |
| `clips.edit_cooldown_seconds` | 60 | Shared cooldown for a stable source moment, including its copies in other jobs. Repeated identical requests return the existing revision. |
| `clips.qa_timeout_seconds` | 180 | Total probing, full decoding and loudness measurement budget; also bounds each clip’s measured delivery-audio correction. Applies at the next check. |
| `clips.qa_sync_tolerance_ms` | 250 | Allowed difference between audio/video stream start or end times, in milliseconds. |
| `worker.retry_base_seconds` / `worker.retry_max_seconds` | `worker.*` (30 / 900) | First and longest wait between retries. |
| `kahani.alignment_medium_model` | off | Hindi word timing with Whisper medium instead of small (about 1.5 GB RAM, about 3x slower). Applies to the next Short. |
| `kahani.alignment_threads` | 2 | CPU threads for Hindi word timing (1-4). |
| `kahani.alignment_timeout_seconds` | 600 | Whole-Short budget for Hindi word timing; lines left over use the estimate and the notes say so. |
| `kahani.render_timeout_seconds` | 1800 | Time one kahani Short's HyperFrames render may run before it is stopped and retried (120-7200). |
| `illustrated.max_images` | 10 | Most new pictures one Illustrated Cuts Short may draw (1-30). Pictures already in `data/illustrated-stills/<job id>/` are reused and not counted; a longer plan stops with a message instead of drawing without a limit. |
| `tech_short.brand` | ProtoTech | Text (1–24 characters). The channel label before the topic in the top-left tag of tech Shorts (PROTOTECH · WEB SECURITY). A spec's own `brand` wins. The topic is chosen automatically from the Short's words (`pipeline/tech_short.infer_topic`) unless the spec sets `topic`. Applies to the next tech Short render. |
| `dashboard.host_data_path` | `/home/uditaswal/docker/tubeforge/tubeforge-dev/data` | Text. Server path of the data folder; the video window shows the full server path of a video from it (the container sees `/app/data`). |
| `dashboard.ssh_target` | `ua` | Text. The SSH login used in the scp command shown under a video. |
| `google_tts.enabled` | off | The default narrator for Kahani Shorts: Google (paid, optional) or the free local Kokoro voice. On: a Short asks Google Cloud Text-to-Speech first, sentence by sentence, and falls back to Kokoro with a note when the key is missing, Google fails or the monthly limit is reached. A single generation or batch short can choose for itself (Studio: **Voice source**, **Google voice**; batch plans: `voice_source:`, `google_voice:`); a video that asks for Google outright with no key fails with the reason. Needs `GOOGLE_TTS_API_KEY` in `.env`. The voice choice (language, model, voice, speaking style, rate), a free **Check key** button and the sample button are in the "Voice: Google (preview)" section at the bottom of the page. See `docs/google-voice.md`. |
| `voice.local_fallback` | off | Operator decision 8 Dec 2026: local narration (Kokoro/Piper) is not good enough to upload. Off: when Google cannot voice a sentence (no key, the monthly limit, an API error) the render stops with the reason instead of switching to Kokoro. On: the old behaviour (Kokoro for the rest of the video, with a note). An explicit per-video "Local voice" choice is still honoured. Saved local narration examples are listed in Media tools → **Voice examples** (`data/voice-examples/<slug>/meta.json` + `voice.m4a`), for comparison only. |
| `google_tts.monthly_char_cap` | 20,000 (live: 5,000,000 since 8 Dec 2026, effectively "until Google stops us") | Most characters sent to Google per calendar month (text plus style line, cached repeats free). Over the limit the call is refused (and, with `voice.local_fallback` off, the render stops). Chirp 3 HD lines (`scripts/tts_lines.py --provider google`) count against this same cap. |
| `elevenlabs_tts.monthly_char_cap` | 10,000 | Most characters sent to ElevenLabs per calendar month (text only; cached repeats free). Over the limit the call is refused before it is sent. See `docs/tts-connectors.md`. |
| `database.busy_timeout_ms` | 30,000 | Longest wait for the database lock before 'database is locked' (1,000-120,000 ms). Read when a connection opens, so it applies after each service restarts. |
| `worker.max_attempts` | `worker.max_attempts` in config (3) | Worker retries for temporary failures (runner down, timeout) before a job fails. |
| `website.publishing_enabled` | off | Allows committing validated companion content bundles to a verified local `prototech-content` repo checkout. Off by default (local export and validation only). |
| `website.repo_path` | empty | Local checkout path of `prototech-content` containing `AGENTS.md`, `CONTENT_PUBLISHING_GUIDE.md`, schemas, and lab component registry. |
| `website.target_branch` | `main` | Target Git branch in `prototech-content` for logical per-episode content commits. |
| `website.export_dir` | `data/website-content` | Local folder where generated companion bundles, validation reports, and publish state ledgers are saved. |
| `website.publish_mode` | `draft` | `draft` keeps generated bundles in draft status; `auto` permits ready-to-publish episodes once a real YouTube video ID is attached. |
| `website.require_approval` | on | Requires explicit operator approval (`--approved-by`) before publishing to `prototech-content`. |
| `website.max_retries` | 3 | Maximum publish retries per episode without regenerating the video (1–10). |
| `website.base_url` | `https://prototech.co.in` | Canonical ProtoTech site base URL used for companion article and Learn course links. |

**Not a setting:** the two-attempt limit per exact source packet is part of the safety contract (`AGENTS.md`). The
automatic retry uses the remaining attempt and never goes past it; a revised brief or new sources is a new packet.

**Why the size check exists.** The fixed writer instructions are about 57,000 characters, so a few long source
pages could push the assembled prompt over the ceiling, and the job used to fail after it was queued. The check
now runs when the request is built (Studio, Batch plans, and "retry as new job"), trims excerpts before they are
hashed into the source packet, and logs what it cut (`tubeforge.prompt_budget`).

## Voice (all videos)

`speech.chunk_chars` (200-600, default 400): the longest piece of text spoken in one go by any video voice (Story, Kahani, Docu). Long
text is split at sentence ends and very short sentences are joined, because Kokoro rushes on long text and is weak on fragments. Read
when a voice-over starts; applies to the next one. See `docs/speech-pipeline.md`.

## Kahani reel delivery

`kahani.reel_delivery` (**on by default** since 3 Dec): the default audio for every Kahani Short that does not choose its own. Reel delivery is the standard delivery changed to match a measured reference reel (`docs/reference-audio-analysis.md`): 0.10 s between lines and 0.25 s between scenes (0.30 and 0.55), internal pauses capped at 0.18 s, Hindi voice speed 1.2 (1.08), a synthesized D drone bed 16 dB under the voice (20), a small pitch and level lift on the question word and key words (`docs/voice-emphasis.md`), quiet **licensed sound effects on the plan's beats** (impact on a flash, whoosh on a flight or journey, sparkle on petals; at most one per 1.2 s, eased under the voice, no chime; recorded with their licences in `audio-provenance.json`), and an ending of music fade, 0.5 s of true silence, then one deep synthesized boom (no recording, no licence). Turn it off to make the standard delivery the default. A single generation or batch short overrides the default either way: **Audio style** in Studio's New generation form, or `audio_delivery: reel|standard` in a batch plan (`docs/batch-plans.md`). Read when a Short is produced; applies to the next one. Listen before relying on it: QA reports more "music close to speech" stretches with the louder bed.

`kahani.cutout_art` (**on by default**): a Kahani Short is drawn from the painted cast-library art (`docs/cutout-renderer.md`) when a library under `data/art` has art for every character of its plan; with any character missing, or with this off, the HyperFrames SVG look is used. Applies to the next Short.

`kahani.emphasis_strength` (100): how strongly the local voice leans on the question word and key words (a pitch accent that rises and falls over the word, plus about 2 dB). 100 is the standard (1.4 semitones; 2.0 for a question word), 0 turns it off, 200 doubles it. Reel delivery and the local Kokoro voice only. See `docs/voice-emphasis.md`.

`story.reel_bed` (off by default): Story Shorts with the synthesized bed use the same low synthesized drone as the Kahani reel delivery (no recording, no licence). A chosen track or a silent bed is never replaced, and the closing boom is not included because it lengthens the picture. Applies to the next Short; listen before leaving it on.

## Video pipelines (read-only)

A panel lists every video pipeline (Story, Kahani, Docu, Long-form script, Clips, Live clips and the retired 16:9 boxes):
what it makes, how a job picks it, whether new jobs can choose it, its renderer and the shared stages it uses. It reads
`GET /api/pipelines`, built from `src/tubeforge/pipeline/registry.py`. Nothing on it is editable. See `docs/render-spine.md`.

## Everything else (read-only)

The page ends with a read-only reference built from the loaded config: every other `config/production.yaml` value with its
current value and how to change it (edit the file and restart; some are locked on purpose and say why), plus the environment
variables that change how runs behave. Secrets show only "set" or "not set". Add new settings by the rules in `AGENTS.md`
("Settings page upkeep").

## Series profile scheduling preferences (review branch)

Batch plans exposes per-profile timezone, daily release slots, dispatch mode and upload lead time (1–10080 minutes). These are versioned content-profile settings stored with the episode at import, not process-global limits. They prefill publishing draft scheduling; editing a profile does not rewrite imported episodes or grant approval to new videos. Draft automatic deadlines are separately armed/cancelled in Publishing and consumed by the existing publisher without a restart. See [series profile workflow](storyline-profiles.md). Signed-in acceptance is pending.

`script.ai_revision_limit` controls operator-requested AI revision rounds along one script's chain (default 2, editable 1–10). It is checked transactionally when queuing the next revision, so changes need no restart. It does not reset a writer's exhausted generation allowance. Revision requests are accepted only from an unclaimed script-review job; failures/exhausted jobs cannot use this action as a retry bypass.

The bounded editor is implemented on the migration branch. These settings govern durable admission and worker execution; the shared dashboard still needs the reviewed branch deployed. The maximum editable duration can be set between 3 and 180 seconds. Invalid minimum/maximum combinations refuse edits with a Settings error. The worker persists the actual render start time and rechecks bounds and admission before rendering.

### Early clip previews

`clips.early_previews` (default false) opts clip analyses whose plan is created after enabling into one provisional preview during transcript analysis. `clips.early_preview_seconds` (default 15, range 3–60) bounds that excerpt without changing final clip length. Both values are read when building clip_plan and remain frozen across job restarts. Completed windows and the final ranking are reused; unresolved dispatches stop for inspection. These settings never raise or reset the existing clip/shared allowance. Provisional media uses a separate source-clip-preview-v1 QA profile and cannot satisfy final selection or rights review.

Known non-English clip sources require an installed multilingual Whisper small/base snapshot beside the configured speech-model cache. **Use the larger speech-to-text model** prefers small when enabled and base when disabled, with the other installed multilingual model as fallback. Missing models stop before paid clip selection. Unknown-language recordings retain the configured model behavior.

`publishing.deadline_batch_limit` limits how many exact reviewed drafts may be armed together from Batch plans → Reviewed series delivery (default 30, editable 1–200). The deadline service reads the value on every request without a restart. The selection is atomic: if one review identity is stale, the action arms none. This setting never authorizes unseen videos or enables Instagram.

Batch plans has a per-plan **Resume missed production days after downtime** checkbox under Overnight production (`catch_up_missed`, default off). It applies on the next scheduler cycle without a restart and uses the existing persisted schedule/run history. Enabled: one oldest saved target per cycle. Off: skipped target-date ranges appear in the last-run report. Saving only the recovery preference preserves the due date. This does not catch up publishing or alter approvals.

`publishing.draft_prepare_limit` limits opt-in exact-approved videos prepared as local drafts per existing publisher cycle (default 1, editable 1–20). Read on every cycle, without restart. The per-profile/episode **Prepare a publishing draft after exact video approval** checkbox queues work only after exact approval; errors stop for attention. Neither control grants post submission or arms a deadline.

`kahani.music_decode_timeout_seconds` bounds decoding of an explicit local catalogue track (default 60 seconds, editable 5–600). The existing reader uses the value at the next music stage without restart. Changed or missing selected files fail rather than substitute music.

`HYPERFRAMES_BROWSER_PATH` selects an already installed Chromium executable for HyperFrames capture; restart the worker after changing it. This avoids a managed-browser download when running under an arbitrary container UID. Child browser config/cache directories use task-local scratch and are cleaned after production; HOME is unchanged.


### Dashboard appearance

Use **Appearance** in the workspace navigation to switch between Black (default) and Navy. The choice is stored in this browser, so other browsers and devices can use their own appearance.

## Kahani Hindi pronunciation profile

The worker uses standard Kokoro Hindi unless `pipeline.kokoro.kahani_hindi_pronunciation`
is set to `true` in its YAML configuration. Restart the worker after changing its
configuration. Newly produced Kahani Shorts then use a local, speech-only profile
that expands the supported Hinglish loanwords, applies explicit Kokoro phonemes
to the three variants of “आठ”, and adds a 140 ms pause between comma-separated
clauses. The original script remains the caption and alignment input. The audio
provenance records `hindi-pronunciation-v1`, and the changed video needs exact
review before delivery.

## Publishing: how a video becomes public

**Settings → Publishing** (stored in `data/publishing/release-mode.json`, not in the settings database): *Only with my password* (default) or *Unlisted, then public after 24 hours*. Turning the second on asks for your password. A missing or damaged file means password. Details: [vidiq-publishing.md](vidiq-publishing.md#how-a-video-becomes-public).
