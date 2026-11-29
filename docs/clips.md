# Clips

Turn one long video into vertical clips: TubeForge reads the transcript, the AI picks the best standalone
moments, and each moment is rendered 9:16 with a face-aware crop, word-synced captions and a hook title.
The Clips page is `/clips` (sidebar: Clips).

## How it fits TubeForge

- **One job type.** A clip job is a normal job with `production_mode=source_clip`: same leases, pause/retry/cancel,
  events, artifacts and quality gate as a Short. States: `source_inspecting` (metadata) → `source_acquiring`
  (records the plan) → `source_analyzing` (download, transcript, AI picks the moments) → `clip_rendering` (renders
  every clip) → `final_ready`. Each stage is resumable from `jobs/<id>/clip-work/state/` after a crash.
- **One database, one queue.** No separate service: the code is the `tubeforge.clips` package, started by the
  existing worker. The package imports nothing from the rest of TubeForge (`tests/test_clips_boundary.py` enforces it,
  and that importing it loads no SQL, S3 or web-framework code); the pipeline reaches it through `pipeline/clip_runs.py`
  and `ClipEngine.analyze` / `render` / `run`.
- **Shared resources.** One worker image (the `clips` extra), one Whisper model (the narration alignment model), one
  yt-dlp pin, one heavy-work lease (a clip render and a Short never render together), one Claude spend ledger.
- **AI through the runner.** The worker never holds a Claude login. Clip selection sends `ClipCompletionRequest`
  (typed, bounded to 48,000 characters, no command/path/model fields) to the host Claude runner, which runs it tool-less
  and counts it in the shared ledger **and** a separate clip limit: `TUBEFORGE_CLAUDE_CLIP_CALLS_PER_DAY` (default 12 per
  24 h) on the runner process. A run uses about six calls; more for long videos.
- **Many clips, one final.** The job's own video is the best-ranked clip (`final`), which follows the usual
  Generations → publication flow. Every other clip is approved on the Clips page: *Approve for publishing* creates a
  child job (`clip_of=<job>:<clip>:<sha256>`) whose video is that exact file; if the file changes after approval the
  child fails instead of publishing it. Nothing is published by the Clips page.

### Clip rights review on the migration branch

The Clips approval action that creates a child job selects the clip. After the child has a final and a Publishing thumbnail, open **Review clip rights and disclosure** on that job. Watch its final, check the thumbnail, choose ownership or permission, supply evidence and attribution, and explicitly answer the platform disclosure question. **Check review evidence** validates the exact video, thumbnail and versioned QA report. **Approve this video, thumbnail and declaration** saves the signed-in operator’s decision.

This screen is IMPLEMENTED with signed-in fixture checks. Opening review prepares the current Publishing thumbnail if missing; evidence checking stays disabled until that image loads, and failures offer a retry. The worker measures clip QA before accepting a final. Three real worker outputs pass technical QA; creative review and real-source rights approval remain pending. Existing placeholder quality reports are rejected by the new review. A new video, thumbnail, QA report or declaration needs a new review. Both publishing paths validate the reviewed pair. Legacy publication preparation uses the Publishing JPEG and invalidates its approval when the rights record changes. The generic job approval endpoint cannot authorize this review. See the [adoption plan](peakcut-adoption-plan.md).

## Operating it

- Enable: `pipeline.source_clips.enabled: true` (default in `config/production.yaml`), then rebuild the worker image.
- Worker modes: `scripts/stackctl.sh clips|shorts|all|status` sets `TUBEFORGE_WORKER_MODES`; a worker in `clips` mode
  leaves Shorts queued and vice versa. Default `all`, one job at a time, so memory stays within the 3 GB worker limit.
- Long videos: a video longer than the limit is **trimmed to its first stretch instead of refused** (the job card says which part is used). On the Clips page you can set *Start at* (`1:05:00`) and *Use at most N minutes* to use any other part; only that part is read (signals, transcription and moment selection stay inside it). The limits are on the Settings page under Clips: *Longest video a clip job reads* (default 720 min, 12 hours) and *Largest download* (default 6 GB).
- Calls: a long video where only the busiest parts are transcribed now shares one call across neighbouring windows (about two to four calls instead of twelve). The daily allowance is the Settings value *Claude calls per day for clip selection* (default 12); a refusal says when the oldest call leaves the 24-hour window. Downloads are cached in `data/cache/clips-source` for 7 days, so a retry or a second job on the same video does not download it again. Downloads that earlier jobs cached in their own folders are hard-linked into the shared cache at the start of the next clip run (no copy, no second 5 GB).
- Config defaults (`config/production.yaml → pipeline.source_clips`): `max_clip_seconds`, `max_source_duration_seconds`, `max_download_bytes` (6 GB, enough for the 4-hour source limit),
  `engaging_only` (transcribe only the windows viewers engaged with: heatmap, timestamped comments, chapters).
- Needs: the Claude runner (`scripts/run_claude_runner.sh`), ffmpeg, yt-dlp. A YouTube 429 on captions only removes
  one fail-soft signal; downloads still work.

## What is in and out

In: YouTube links, local Whisper (engaging windows or whole video), AI moment selection with hook/engagement/value/shareability
scores, hook titles, opening cleanup, still-footage skipping, face-aware vertical crop, split screen, captions, atomic
clip files, resume without duplicates.
Out for now (deliberately): paid downloaders and transcription, other AI providers, accounts/billing, social posting
(TubeForge's own publishing is used), the series/recap/trailer/topic workflows (the code is present but not exposed),
Twitch/Kick (present, not exposed), B-roll (needs a Pexels key).

## Verification status

IMPLEMENTED and tested with fake media (`tests/clips/`, `tests/test_clips_engine.py`, `tests/test_clips_api.py`,
`tests/test_clip_runner.py`, orchestrator tests); Clips page checked signed in at 1280, 820 and 390 px.

**Real run, 17 Nov 2026 (engine called directly, outside Docker, through a runner on a temporary socket that counted
against `dev`'s Claude ledger):** a 175-minute podcast, three clips requested, captions on. Result: three 1080×1920
H.264/AAC 30 fps clips of 33–40 s with a hook title, AI scores (68–72), word-synced captions with the spoken word
highlighted, and the speaker kept in frame by the face-aware crop (checked on contact sheets and a full frame).
Loudness −15.1, −15.7 and −14.2 LUFS. It took 19 minutes plus the download. At that point Docker and the clip QA profile
were unverified. The 24 November three-clip worker run now covers that technical path; a side-by-side benchmark against another tool remains pending.
Findings from the run:

- `faster-whisper 1.2.1` fails with PyAV 17 or later (`open() got an unexpected keyword argument 'metadata_errors'`);
  the `clips` extra now pins `av>=14,<17`.
- The per-job download cap (2 GB, `YOUTUBE_DOWNLOAD_MAX_BYTES`) rejects a 175-minute source (2.9 GB at 1080p); the run used 4 GB.
- Without a JavaScript runtime yt-dlp cannot use section downloads, so it downloaded the whole video (about 2.8 GB, 30 min at 3 MB/s).
- A 175-minute video is read in 13 windows and used all 12 of the day's clip calls, so the last window and the final ranking
  were skipped ("Analysis window 13/13 failed", ranking kept first-pass order). Long sources need a higher
  `TUBEFORGE_CLAUDE_CLIP_CALLS_PER_DAY` or larger windows; a typical 30–60 minute video needs about 6.
- That run's loudness missed the target by up to 0.7 LUFS. The host adapter now measures every delivery and applies two-pass correction when needed.
- A failure inside the engine (download cap, runner limit, no usable moments) now fails the job with a reason, or retries when it may recover (runner unreachable, timeout); it used to escape as an unclassified error and crash the worker. The lease is renewed by a keepalive poll during long downloads and renders.
- After a long download the engine used to copy the whole file into its source cache (5 GB, about 10 minutes on this disk, no CPU use, which looks like a hang); it now hard-links it. The Clips page shows each running job's stage, percent, what it is doing now, how much it has written to disk, and warns if nothing has changed for 5 minutes.
- `/tmp` on this host is a 1.9 GB RAM disk: keep job work folders on the data volume.

## Later, decide before this work is finalized

- **Performance loop** (published clips' views steer future clip picks): needs real upload data; deferred. **Ask the operator
  before the branch is finalized.**
- **Bounded clip editor — operator approved, 23 Nov.** The [PeakCut adoption plan](peakcut-adoption-plan.md) proposes a bounded editor after clip review, rights disclosure and worker QA are verified. The wider timeline editor remains deferred.
- Other workflows (series, recap, topic, trailer), Twitch/Kick, B-roll.
- Instagram publishing stays parked (see HANDOFF).

## Speed

- **Where the time went.** Each clip job card on the Clips page has a "Where the time went" list: download, preparing, transcription,
  AI, the chosen-sections download, and every clip's render, each with its duration. It is read from `jobs/<id>/clip-work/timings.json`
  and survives restarts. Use it before tuning anything.
- **Sections only (default on, Settings → "Download only the parts the clips need").** The audio is downloaded first, the AI picks the
  moments, and only those sections of the video are fetched. Measured on the 175-minute podcast from this machine (about 2.4 MB/s): audio
  170 MB in 79 s, then two padded sections (35 MB) in 178 s, about 4.5 minutes and 213 MB in total, against 30-45 minutes and 2.8-5.3 GB
  for the whole video. If a section download fails the job falls back to the whole video by itself.
- **Parallel pieces (Settings → "Download pieces at the same time", default 1).** Measured: the audio took 69 s with 1 connection and
  79 s with 4, so on this connection it does not help (the bandwidth is the limit). Raise it only on a faster line.

## When YouTube says "Sign in to confirm you're not a bot"

YouTube sometimes refuses a download from a server it does not trust. The worker already uses a JavaScript runtime for YouTube's
player check. If it still refuses, give it your YouTube cookies:

1. In a browser where you are signed in to YouTube, export the cookies for `youtube.com` as a Netscape `cookies.txt` file (a
   browser extension such as "Get cookies.txt LOCALLY" does this).
2. Save it as `data/config/youtube-cookies.txt` (the folder is git-ignored). No restart is needed; the Clips page strip shows "YouTube cookies found".
3. Retry the job.

Use a spare Google account if you can: the cookies are a login for that account, and YouTube can flag an account that is used for
automated downloads. They are passed to yt-dlp only and are never logged or saved with a job. Cookies expire; export them again if the error returns.

## Decision log

Each clip job writes `decisions.jsonl` in its `clip-work` folder (`clips/decisions.py`) and the Clips page shows it as "Why these clips". It records which viewer signals existed (most-replayed heatmap, chapters, auto-captions, timestamp comments), which parts of the video were transcribed and why, every AI pick with its reasoning and scores, what was dropped or left out afterwards, and per clip whether faces were found or the default crop was used and whether captions were burned in or skipped (with the reason). Logging never changes a result.

## How moments are chosen

Only the busiest parts of a long video are transcribed, so what picks them matters most. Signals, strongest first:

1. **Most-replayed heatmap** (not present on live streams or small videos).
2. **Live-chat replay**: messages per 30 s of a finished stream, read with yt-dlp. A burst of chat marks the funny, tense or shocking moment. Only a rise above the stream's usual level counts, so a busy chat does not mark every minute. Not every stream has it: when the replay is off or missing, the decision log says `chat-missing` and the job carries on without it.
3. **Timestamps in comments**, weighted by likes.
4. **Loudness**: the audio is decoded at 8 kHz and measured per 30 s (`audio-energy.json` beside the media). Loud stretches add a weaker score.
5. **Auto-caption pace and chapters.**

The AI always gets a default goal (`DEFAULT_GOAL` in `clips/engine.py`): each clip should make a viewer want to watch the whole video, with a hook, a payoff, and no mid-thought starts. The operator's own notes follow it.

The Settings page has "Use the larger speech-to-text model" (Whisper small.en when its folder is present under `data/benchmark/models`, otherwise base.en). It mishears less and takes about three times as long per minute of speech.

## Measured clip QA profile

The worker writes a versioned `source-clip-v1` quality report bound to the final’s SHA-256 and QA inputs. It checks video/audio presence, 1080×1920 geometry, 30 fps, configured duration bounds, stream start/end drift, full decoding, encoded loudness from −15 to −13 LUFS and true peak at most −1.5 dBTP. Old placeholder reports are rechecked when the worker reaches quality review. Changing QA inputs invalidates its cached measurement.

Run `scripts/with_disk_tmp.sh python .agents/skills/om-video-quality/qa_check.py <job folder> --profile=clip --json` in the project environment. Clip manifests also select this profile automatically. It requires the final media and clip plan, with no generated narration package. Review the actual video, captions and mix separately before creative acceptance.

The Clips Settings group exposes the minimum duration, total QA time budget and stream-sync tolerance. The job’s snapshotted maximum clip duration supplies the upper bound. Cancellation polls the existing worker guard during hashing, decoding and loudness analysis.

Optional YouTube engagement lookup is bounded by `clips.signal_fetch_timeout_seconds` in Settings (90 seconds by default, snapshotted for new jobs). If comments, captions or chat take too long, their lookup process and helpers are stopped, and selection continues using measured audio and spread windows within the chosen source range. Downloaded media is retained for resume.

Long-VOD section downloads accept playlists up to the fixed 32 MB response safety boundary; media remains subject to the job's download cap. The independent direct fallback now counts bytes while downloading and stops without retrying another provider when that cap is crossed. A saved transcript/model selection remains separate from completed media analysis, so acquisition recovery can reuse it.

The renderer leaves AAC headroom, and the host adapter measures all finished clips before artifact registration. Out-of-target audio gets a measured second pass with copied video frames and a separate content-addressed delivery file; acceptable clips keep their original bytes. Corrections retain source-map/caption sidecars, verify their cached checksums, use the QA timeout setting and honor cancellation. Encoded padding is constrained to the video length. Existing reviewed files keep their original bytes and require a new artifact and approval for any change.

On 24 November, three real captioned clips from the supplied finished source passed technical QA at 27.493, 29.861 and 37.833 seconds, with −14.15, −14.20 and −14.28 LUFS. The two corrected clips retain all 821 and 894 decoded video-frame hashes; the third was already compliant. The actual signed-in/Docker run reused saved real renders after acquisition and loudness fixes and stopped for publication approval. One Claude selection call cost $0.1375689 within the approved four-call/$6 cap. Contact sheets were inspected; full playback/mix and creative acceptance remain pending. Evidence and limits are recorded in the adoption plan.

New renders store a stable clip ID derived from the source host/id and ordered proposed source ranges, independently of numbering, titles and MP4 checksums. Selecting a clip into its own publishing job preserves this ID. Existing manifests remain readable; missing timing identities require explicit adoption before editor use. The bounded editor now exposes saved-word trim, hook, captions/template and automatic/center framing controls. Wider timeline editing remains deferred.

The internal revision service now adopts older manifests into an immutable, checksum-bound identity record without rewriting the original manifest or final. It admits one pending edit per stable source moment across retained jobs, coalesces identical retries, rejects stale bases and enforces the Settings duration/cooldown limits. Source metadata and the analyzed source-window checkpoint are bound to the adopted identity. Admission and cancellation are audited. The signed-in Clips editor submits these edits through the normal leased worker; explicit selection makes a ready revision the source job’s registered publishing final. Admission now creates a typed worker job atomically. It restores retained source media/words, renders a named immutable artifact, runs technical QA and stops at a preview. Revisions cannot be registered or reviewed for publishing directly. Retry exhaustion releases admission atomically with the job lease; pause/resume reuses the admitted revision after its cooldown.

A real second-clip revision from ZIPCptw_Otg starts at the saved word “chat” (908.250 s), ends at 934.720 s and produces 26.525 seconds at 1080×1920/30 fps. Its worker job is 1ad3976d76584fb793326da278e8969f. All nine standalone clip QA checks pass, at −14.40 LUFS / −2.44 dBTP. The registered originals remain byte-identical and the unselected revision refuses publication. Opening/contact frames were inspected; full listening and creative acceptance remain pending. This proves the internal worker path, not a finished editor UI.


## Revise and select a saved clip

Open **Edit clip** on its source job. Set source ranges in seconds or use **Choose saved words** to place the start/end on saved word timestamps. Change the on-screen hook, burned-in captions, caption style or automatic/center framing, then explicitly press **Render revision**. Total edited duration is 3–180 seconds subject to Settings; pending renders and the configured cooldown prevent repeated admission. Loading words and rendering reuse saved analysis, with no new selection call. Reaction/gameplay layout is not offered by this editor yet.

The original clips remain intact. Each revision has its own preview and named artifact. **Use this revision** explicitly selects a finished, passing revision as the source job’s final. Selection checks the current base, current selection and exact video hash; it refuses stale choices or a submitted delivery. It retains the selected file independently of revision-job retention. The worker prepares metadata and a fresh thumbnail before review becomes available. Review the selected video/thumbnail and declare rights and disclosure again; an older approval cannot authorize the new selection. Editing a posting title is separate from this burned-in hook.

Real browser acceptance on 25 November exercised edits to clips one and two using saved words, including a captioned center crop and an automatic layout with captions disabled. Both completed through the leased worker; selecting the second prepared a fresh review thumbnail. At 390/768/1440 px the signed-in editor preserved unsaved input across refresh, loaded the selected preview and kept approval disabled without a rights declaration. All nine standalone QA checks passed for both outputs (3.700 s at −13.86 LUFS and 4.100 s at −14.19 LUFS). Original clip hashes and the original final.mp4 are unchanged. Contact sheets were inspected; full listening/creative acceptance is still pending. This feature is IMPLEMENTED, not a production deployment or operator approval.


## Selection-call admission

Before a fresh transcript analysis, the engine counts its actual windows after sparse-window packing and plans one call per window plus one comparative rerank for multiple windows. It records this forecast in the job’s decisions. The host runner’s read-only `InspectClipBudgetV1` operation reports current clip/shared calls and remaining shared spend, without launching Claude or changing the ledger. A plan that cannot fit the remaining call allowance is refused before selection. Cached analyses and saved-word edits require no new selection admission.

The forecast excludes schema repairs, transient retries and later optional AI stages; it is not a cost quote, allowance reservation or completion guarantee. Concurrent work can consume the allowance after inspection, so every real call still passes the host gates. A quota refusal during window analysis or reranking now fails explicitly rather than silently returning partial selection. Windows still waiting for concurrency do not launch once that refusal is known; already running calls may finish. Existing non-quota analysis/rerank fallback behavior is unchanged.

Deployment requires the matching host runner version and a runner restart alongside the worker update. Older runners fail with an explicit capability/version message and do not receive a completion as a fallback. No shared runner has been restarted for this held branch. The daily clip allowance remains 12 inside the shared call/spend caps; changing it is an operator decision on Settings and does not reset usage. Before acquisition, clip_plan now stores an advisory duration/source-part forecast using the same time-window boundaries as transcript selection. It explicitly excludes sparse packing, retries and later optional AI stages; unknown duration has no invented count. Exact forecasting and allowance admission still happen after transcript preparation. The operator’s allowance decision remains pending.

## Gameplay layout (saved-clip editor)

*IMPLEMENTED — see `docs/clip-gameplay-handoff.md` for evidence and limits.* In the clip editor, **Framing → Gameplay with camera view** renders a 1080×1920 revision with the camera (if any) in a panel on top and the gameplay fitted without stretching below it, over a blurred copy of the game. The hook sits in the gutter between the two and the captions in the gutter below, clear of the camera and the game.

- **Contract:** `ClipEdit.framing = "gameplay"` carries `framing_spec` (`domain/clip_edits.py`): an optional `camera` rectangle, an optional `gameplay` rectangle (default: the whole frame) and `hide_camera_in_gameplay`. Rectangles are fractions of the **source** frame (0–1, origin top-left), rounded to 1/10 000, finite, at least 4% wide and tall and inside the frame. An empty spec is the deliberate no-camera layout. Edits without a spec serialize exactly as before, so every earlier admission keeps its identity; a different crop is a different revision identity and render workspace. `reaction` framing is not offered (automatic framing already uses the reaction layout when it detects one) and is refused at the API.
- **Rendering never detects.** The rectangles are exactly what the creator accepted. **Look for a camera** runs a local, conservative detector on the retained source video (no model call, no weights downloaded) and only *proposes* a rectangle (dashed box); it never replaces the crop you placed. Outcomes: *camera* (confident), *possible* (estimate or partial presence — check it), *no_camera* (with reasons), *unavailable*. A face is required, in a stable place, with live movement, and a border on every side; a scoreboard, a static HUD portrait, a moving character or a camera visible in less than 40% of the samples is not proposed.
- **Source frames** exist only when the source video is retained on this machine (a clip analysed from audio only has none); then the crop controls say so and *Gameplay without a camera* is still available.
- Limits: face-less cameras (empty chair, mask or avatar), several stable faces, and cameras without any border contrast are reported as *possible* or *no_camera*; a camera that disappears mid-clip is flagged, not tracked; the camera crop is fixed for the whole clip.
## Caption language

The saved-clip editor offers original words, Hindi/Arabic romanization and English translation through a typed host Claude operation. Original captions and already-English passthrough make zero model calls. Transformations share the clip-selection daily allowance and shared runner budget; no allowance was increased. A changed result preserves original text and line timing and requires review. Public controls, durable receipt reuse and phrase rendering are implemented; the restarted dev Claude runner advertises the matching contract. Fluent real-sample checks remain pending. See [the backend contract](clip-caption-language-contract.md).

### Outcome identity and consolidated migration

The consolidated migration is merged to dev and its application services were rebuilt and recreated. Main is unchanged. The read-only outcome report attaches normalized YouTube observations only when publication, source job, channel and remote video identity agree. Unbound or other-platform observations remain unavailable. A saved reviewed selection identifies its revision even when two renders have identical bytes; legacy hash-only matches remain unknown when ambiguous. The page also says when the current selection cannot be verified. Changing selection with identical bytes still requires new review. Prepared selected-revision drafts from before selection identity was saved must be prepared/reviewed again, without re-rendering or resetting any allowance.

### Provisional previews during analysis

On the migration branch, Settings → `clips.early_previews` enables one short, captioned 360×640 preview after an analysis window completes. It is off by default. `clips.early_preview_seconds` controls the excerpt (3–60 seconds, default 15); both values freeze when the worker creates the clip plan. The preview appears separately on `/clips`, preserves playback during background refresh, and cannot be selected, approved or published. Final clips still compete across all transcript windows, including later moments.

Completed window replies, ranking and the preview are durably cached against the source/request. Resume reuses them without another selection call. A launched call with no durably recorded result stops for inspection rather than automatically charging again. Existing call and spend limits remain unchanged. Preview files have their own checksum and QA profile; final review still requires full-resolution final QA and exact-artifact approval.

Qualification used saved speech words and actual controlled-source media, with no model/transcription/network calls. The real preview passed technical QA and waveform alignment within one frame; authenticated 390/768/1440 px browser checks preserved playing video during updates. Fresh-source A/B speed and whole-video listening remain unverified; keep the setting off pending those checks.

### Captions on saved live moments

Saving a live moment chooses the interval before the clip worker runs. With captions enabled, the worker still transcribes that saved local media with Whisper; it never asks the selection model to choose the interval again. Timed words are checkpointed and restored on render resume. A requested caption render without recognized speech refuses clearly instead of producing a title-only clip labelled as captioned. Captions off skips transcription. Saved-moment bounds retain fractional seconds and bypass sentence snapping, pause removal and teaser insertion.

Earlier saved-moment finals may have only their headline despite captions being enabled. Use **Retry as new** with captions enabled, then review the new video and thumbnail. This repair does not overwrite those existing finals. Local transcription needs the repository's pinned dependencies, including `av>=14,<17` with faster-whisper 1.2.1; a stale benchmark environment with PyAV 19 is incompatible.

### Preset editor starting choices

Presets can save caption style, caption language, spoken language and framing alongside the existing run inputs and posting templates. These choices are frozen separately when the job is created. Changing or archiving the preset never changes that job. Opening its original clip fills the editor; a selected revision keeps its explicit edits. Creating a preset never renders or calls a model. Gameplay defaults do not accept a camera crop for you. Turning captions off for a run also disables its inherited language adaptation.

When source inspection reports a non-English language, clipping uses an installed multilingual small/base Whisper snapshot beside the configured speech-model cache. It refuses before selection if neither is available, rather than transcribing Hindi or Arabic with an English-only model. Unknown-language sources retain the existing configured model behavior. No model is downloaded automatically.

The local upload adapter follows the asynchronous workflow contract; local durable files never need remote copying. The worker image includes Noto core fonts for Devanagari fallback. Installed language support does not guarantee accurate speech recognition: review the saved words and rendered captions, especially Hindi gameplay with mixed English/game audio, before approval.

The live recorder also discovers installed faster-whisper snapshots in `data/benchmark/models` on the shared data volume. It retains the existing Hugging Face cache/model preference and never downloads a model during discovery. `TUBEFORGE_LIVE_WHISPER_MODEL` still selects an installed name or explicit folder.

Adapted captions retain a line identifier per phrase so adjacent phrases cannot share or overlap a subtitle event. After the phrase-layout repair, adapted edit admissions create a new revision instead of returning an older render of the same edit; selecting it regenerates the thumbnail and requires fresh review. Original edit JSON is unchanged. Captioned revisions carry a layout version so corrected renders receive new identities; caption-disabled edit identities are unchanged.

Original RTL captions use one uninterrupted text run per word group to preserve Arabic reading order; per-word colour changes are suppressed for these groups. Latin captions retain their normal emphasis and animation. Captioned revision admissions and renderer workspaces share `caption-layout-v3`, preserving previous artifacts and requiring review of new results.

## YouTube Live recorder

Public active YouTube links now use a dedicated live provider in the existing Live clipping workflow, including separate audio/video HLS inputs. It captures the current rolling window without waiting for the broadcast to end. Finished videos stay in ordinary clipping. Setup, configurable deadlines and the fresh-live qualification limit are in [YouTube Live recording](youtube-live-recorder.md).
