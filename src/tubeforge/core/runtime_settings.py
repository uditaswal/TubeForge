"""Operator-editable runtime settings, shared by the web server and the worker.

Values live in ``data/config/runtime-settings.json`` (the ``data`` folder is bind-mounted into every
container), so a change made on the dashboard Settings page applies to the next job without a restart.
Only the settings registered below can be changed, each with a type and a range; everything else stays
in ``config/*.yaml``. The two-attempt allowance per source packet is deliberately not here: it is part of
the safety contract in AGENTS.md.
"""
from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Callable

DEFAULT_PATH = Path(os.environ.get("TUBEFORGE_RUNTIME_SETTINGS", "data/config/runtime-settings.json"))
AUDIT_LIMIT = 200


@dataclass(frozen=True)
class Definition:
    key: str
    group: str
    label: str
    help: str
    kind: str                       # "int" | "bool" | "text" (minimum/maximum bound its length)
    default: Callable[[Any], Any]   # config default, from the loaded Settings
    minimum: int | None = None
    maximum: int | None = None


def _claude_ceiling() -> int:
    """The Claude runner refuses prompts above its own ceiling, so a larger value here would only fail later."""
    return int(os.environ.get("TUBEFORGE_CLAUDE_MAX_PROMPT_CHARS", "90000"))


DEFINITIONS: tuple[Definition, ...] = (
    Definition("prompt.max_chars_claude", "Script prompt size", "Largest Claude script prompt (characters)",
               "The assembled writer prompt may not exceed this. The Claude runner has its own ceiling (90000 unless the "
               "TUBEFORGE_CLAUDE_MAX_PROMPT_CHARS environment variable says otherwise), so values above it are clamped.",
               "int", lambda s: s.pipeline.claude.max_prompt_chars, 20_000, 200_000),
    Definition("prompt.max_chars_codex", "Script prompt size", "Largest Codex script prompt (characters)",
               "Same limit for the Codex writer.", "int", lambda s: s.pipeline.codex.max_prompt_chars, 20_000, 200_000),
    Definition("prompt.auto_trim_sources", "Script prompt size", "Trim long source excerpts to fit",
               "When the prompt would be too large, shorten the longest source excerpts (at a sentence end) while the request "
               "is built, so it is checked before anything is queued. Off means a too-large brief is refused instead.",
               "bool", lambda s: True),
    Definition("prompt.min_chars_per_source", "Script prompt size", "Smallest excerpt kept per source (characters)",
               "Trimming never goes below this. If the sources still do not fit, the brief is refused with the numbers.",
               "int", lambda s: 1_500, 500, 10_000),
    Definition("prompt.margin_chars", "Script prompt size", "Safety margin (characters)",
               "Room left under the limit for the repair and editor passes.", "int", lambda s: 2_500, 0, 20_000),
    Definition("script.require_verified_sources", "Your own scripts", "Require verified sources and independent research",
               "On (the default): a notes-only brief is first researched on the web, every factual claim must trace to a source, and a script is "
               "refused when the evidence is thin. Off: your notes, script or reference transcript are accepted as the evidence, no web research "
               "runs, source-card checks are skipped and the writer is told not to refuse for missing sources. Fewer failures and less spend, but "
               "nothing checks the facts: you vouch for them. Applies to the next job.",
               "bool", lambda s: True),
    Definition("publishing.deadline_batch_limit", "Publishing", "Reviewed drafts armed in one action",
               "Maximum exact reviewed drafts that can be armed together. Applies to the next request without restart; never approves unseen videos.", "int", lambda s: 30, 1, 200),
    Definition("publishing.draft_prepare_limit", "Publishing", "Approved videos prepared per worker cycle",
               "Maximum opt-in exact-approved videos turned into local drafts in one publisher cycle. Applies on the next cycle without restart. Never submits or arms a post; errors need an operator decision.", "int", lambda s: 1, 1, 20),
    Definition("kahani.music_decode_timeout_seconds", "Kahani Shorts", "Time allowed to read selected music (seconds)",
               "Time to decode a selected local catalogue track using the existing audio reader. Applies at the next music stage without restart; a missing or changed explicit selection fails instead of substituting music.", "int", lambda s: 60, 5, 600),
    Definition("script.ai_revision_limit", "Your own scripts", "AI revision rounds per script",
               "Operator-requested revision rounds allowed along one script's revision chain. Applies to the next revision request without a restart. Each round keeps the writer's existing two-attempt allowance and still needs exact review.", "int", lambda s: 2, 1, 10),
    Definition("script.exact_by_default", "Your own scripts", "Use every script I provide word for word",
               "When on, any script you give (Studio box, batch `script`/`narration`) is used exactly: the writer only plans the "
               "visuals around it, your wording is forced back in, and the hook/craft/number checks are skipped. Off means a script is "
               "fitted and checked like AI-written text unless the short sets exact itself. The script is re-cut into scenes and the video length follows it. You vouch for the facts.",
               "bool", lambda s: False),
    Definition("generation.auto_retry_rejected", "Retries", "Retry a rejected script automatically",
               "When the writer's script fails validation and the source packet still has an attempt left, queue the next "
               "attempt by itself instead of stopping. It never exceeds the two-attempt allowance.",
               "bool", lambda s: True),
    Definition("reference.use_transcript_as_script", "Reference videos", "Use the reference transcript word for word by default",
               "When on, preparing a Short from a reference starts with \"use the transcript exactly as the script\" selected. Off starts with "
               "fresh AI narration. Either way you can change it for each Short before queueing.",
               "bool", lambda s: False),
    Definition("clips.max_source_minutes", "Clips", "Longest video a clip job reads (minutes)",
               "A longer video is not refused: the job reads the first stretch of this length (or the part you pick on the Clips page) "
               "and says so on the job card. Raise it for long shows; the engine only transcribes the busiest parts, but a long video is a big download.",
               "int", lambda s: s.pipeline.source_clips.max_source_duration_seconds // 60, 10, 720),
    Definition("clips.claude_calls_per_day", "Clips", "Claude calls per day for clip selection and caption language",
               "Selection and optional caption translation/romanization share this allowance inside the shared runner call and spend limits. "
               "Original captions use no call. A caption transformation uses one call with no automatic paid repair. "
               "The Claude runner reads this on every request, so a change applies immediately.",
               "int", lambda s: 12, 1, 40),
    Definition("clips.max_download_gb", "Clips", "Largest download for one clip job (GB)",
               "The video is stopped if its download would pass this size. A 4-hour 1080p video is about 6 GB.",
               "int", lambda s: -(-s.pipeline.source_clips.max_download_bytes // 1_000_000_000), 1, 200),
    Definition("clips.direct_sections", "Clips", "Download only the parts the clips need",
               "On: the audio is downloaded first, the AI picks the moments, and only those sections of the video are fetched (minutes instead "
               "of the 30-45 it takes to download a 5 GB show). Off: the whole video is downloaded first. If a section download fails the "
               "job falls back to the whole video by itself.", "bool", lambda s: True),
    Definition("clips.download_connections", "Clips", "Download pieces at the same time",
               "How many pieces of a video are fetched in parallel. Measured on this connection (about 2.4 MB/s) 1 and 4 took the same time, "
               "so the default is 1; raise it only on a faster connection.",
               "int", lambda s: 1, 1, 8),
    Definition("clips.max_clip_seconds", "Clips", "Longest clip (seconds)",
               "No clip is cut longer than this. The Clips page asks for a length per job; the shorter of the two applies.",
               "int", lambda s: int(s.pipeline.source_clips.max_clip_seconds), 10, 900),
    Definition("clips.engaging_only", "Clips", "Transcribe only the parts viewers engaged with",
               "On: only the busiest parts of a long video (peaks in replays, comments, chapters) are transcribed, which is far faster. "
               "Off: the whole video is transcribed, which can take hours on this machine.",
               "bool", lambda s: bool(s.pipeline.source_clips.engaging_only)),
    Definition("live_clips.buffer_minutes", "Live clipping", "Rolling buffer per recording (minutes)",
               "A recording keeps only this much of the most recent stream on disk; older segments are deleted (except ones a queued capture still needs). Applies to the next prune.",
               "int", lambda s: 10, 1, 120),
    Definition("live_clips.max_buffer_gb", "Live clipping", "Largest buffer per recording (GB)",
               "A hard cap on the disk a recording's buffer may use, whatever the stream's bitrate. The oldest unneeded segments are deleted first.", "int", lambda s: 4, 1, 50),
    Definition("live_clips.segment_seconds", "Live clipping", "Segment length (seconds)",
               "The stream is saved in pieces of about this length; a capture waits at most one piece for the end of the moment. Applies to recordings started after the change.",
               "int", lambda s: 4, 2, 10),
    Definition("live_clips.max_capture_seconds", "Live clipping", "Longest saved moment (seconds)",
               "\"Save last N seconds\" is limited to this (and never above the longest clip on this page: Clips, Longest clip).", "int", lambda s: 60, 10, 600),
    Definition("live_clips.max_recordings", "Live clipping", "Recordings at the same time",
               "Starting another recording while this many are running is refused. Each one writes to disk continuously.", "int", lambda s: 1, 1, 4),
    Definition("live_clips.retention_minutes", "Live clipping", "Keep a stopped recording's buffer for (minutes)",
               "After you stop a recording you can still save moments from its buffer for this long; then it is deleted. Moments already saved are unaffected.", "int", lambda s: 60, 0, 1440),
    Definition("live_clips.min_free_gb", "Live clipping", "Free disk space to leave (GB)",
               "A recording is refused if starting it could leave less than this free (its buffer cap is counted).", "int", lambda s: 5, 1, 200),
    Definition("live_clips.reconnect_attempts", "Live clipping", "Reconnect attempts before a recording fails",
               "When a stream cannot be opened, the recorder retries with growing waits; after this many failures the recording is marked failed with the reason.", "int", lambda s: 5, 1, 30),
    Definition("live_clips.lease_seconds", "Live clipping", "Recorder lease length (seconds)",
               "The recorder renews its claim on a recording every couple of seconds. If it dies, another recorder can take over after this long; the stream is not recorded in between, so a shorter time loses less. Too short and a busy recorder can lose a recording by mistake.",
               "int", lambda s: 15, 6, 120),
    Definition("live_clips.resolve_timeout_seconds", "Live clipping", "Platform link resolution deadline (seconds)",
               "How long the recorder waits for a platform to return its current live media links before retrying. Applies to the next resolution.",
               "int", lambda s: 60, 10, 180),
    Definition("live_clips.read_timeout_seconds", "Live clipping", "YouTube media read deadline (seconds)",
               "How long a YouTube HLS input may stop returning data before the recorder reconnects. Applies to the next connection.",
               "int", lambda s: 15, 5, 120),
    Definition("live_clips.poll_seconds", "Live clipping", "How often a monitored channel is checked (seconds)",
               "The recorder asks the platform whether each monitored creator is live this often. Checks that fail are retried with growing waits. Lower is faster to react but asks the platform more often.", "int", lambda s: 60, 5, 900),
    Definition("live_clips.offline_stop_minutes", "Live clipping", "Stop a recording after the stream has been gone for (minutes)",
               "When a stream drops the recorder keeps trying to reconnect. If the creator stays offline this long the recording is stopped as ended (saved moments stay).", "int", lambda s: 5, 1, 120),
    Definition("live_clips.auto_min_gap_seconds", "Live clipping", "Automatic moments: minimum gap (seconds)",
               "Two automatic captures from the same recording are at least this far apart; a trigger inside the gap is counted as suppressed, not saved.", "int", lambda s: 90, 10, 3600),
    Definition("live_clips.auto_max_per_hour", "Live clipping", "Automatic moments: most per recording per hour",
               "Once this many have been saved in the last hour, further automatic triggers are counted as suppressed.", "int", lambda s: 6, 1, 60),
    Definition("live_clips.moment_before_seconds", "Live clipping", "Automatic moment: seconds before the trigger",
               "How much of the stream before the trigger is kept. Before + after may not exceed the longest saved moment.", "int", lambda s: 20, 5, 120),
    Definition("live_clips.moment_after_seconds", "Live clipping", "Automatic moment: seconds after the trigger",
               "How much of the stream after the trigger is kept (the capture waits for it to be recorded).", "int", lambda s: 10, 2, 60),
    Definition("live_clips.loudness_hold_ms", "Live clipping", "Loudness trigger: how long it must stay loud (ms)",
               "A loud burst shorter than this is ignored (a single clap or click).", "int", lambda s: 400, 100, 5000),
    Definition("live_clips.analysis_backlog_seconds", "Live clipping", "Analysis counts as delayed after (seconds behind)",
               "If automatic triggers have not looked at recorded media for longer than this, the panel says the analysis is delayed.", "int", lambda s: 30, 10, 600),
    Definition("live_clips.analysis_budget_seconds", "Live clipping", "Analysis work per check (seconds of media)",
               "The most recorded media the triggers analyse per pass, so analysis never starves recording or renders. If it cannot keep up it reports delayed.", "int", lambda s: 20, 4, 120),
    Definition("live_clips.phrase_window_seconds", "Live clipping", "Spoken phrases: length of audio transcribed at once (seconds)",
               "Transcription runs on batches of recorded audio this long, one batch at a time, under the shared heavy-work lease.", "int", lambda s: 20, 10, 60),
    Definition("live_clips.phrase_max_minutes_per_hour", "Live clipping", "Spoken phrases: most audio transcribed per hour (minutes)",
               "A cap on local transcription per recording per hour. Beyond it the panel says phrase detection is paused for the budget.", "int", lambda s: 20, 1, 120),
    Definition("live_clips.chat_baseline_seconds", "Live clipping", "Chat trigger: how much earlier chat counts as the baseline (seconds)",
               "A spike must be well above the number of different chatters seen over this period before it.", "int", lambda s: 120, 30, 900),
    Definition("live_clips.db_retry_seconds", "Live clipping", "How long a busy database is retried (seconds)",
               "When the database is locked by other work, a live analysis step waits and retries for up to this long. If it is still busy the recording's status says analysis is delayed and the step is tried again on the next pass.",
               "int", lambda s: 10, 1, 120),
    Definition("live_clips.captions", "Live clipping", "Add captions to saved moments",
               "On: a saved moment's clip is transcribed on this machine for word-by-word captions (slower). Off: the clip is made without captions. No AI service is used either way.",
               "bool", lambda s: False),
    Definition("clip_uploads.max_gb", "Clip uploads", "Largest recording you can upload (GB)",
               "An upload bigger than this is refused before it starts. The disk needs room for the parts and the assembled file at the same time.",
               "int", lambda s: 6, 1, 50),
    Definition("clip_uploads.max_minutes", "Clip uploads", "Longest recording you can upload (minutes)",
               "A recording longer than this is rejected when it is checked after upload. Keep it at or below the longest video a clip job reads.",
               "int", lambda s: s.pipeline.source_clips.max_source_duration_seconds // 60, 1, 720),
    Definition("clip_uploads.chunk_mb", "Clip uploads", "Size of each uploaded part (MB)",
               "The browser sends the file in parts of this size. Smaller parts resume sooner after a dropped connection; larger parts mean fewer requests. Applies to the next upload.",
               "int", lambda s: 8, 1, 64),
    Definition("clip_uploads.session_hours", "Clip uploads", "How long an unfinished upload is kept (hours)",
               "An upload that is not finished within this time is abandoned and its parts are deleted, so you can resume only within this window.",
               "int", lambda s: 24, 1, 168),
    Definition("clip_uploads.keep_days", "Clip uploads", "Keep an unused uploaded recording for (days)",
               "A stored recording whose clip job has been deleted is removed after this many days. A recording that a clip job still uses is never removed.",
               "int", lambda s: 7, 1, 90),
    Definition("clip_uploads.min_free_gb", "Clip uploads", "Free disk space to leave (GB)",
               "A new upload is refused when it would leave less than this free (twice the file size is needed while it is assembled).",
               "int", lambda s: 5, 1, 200),
    Definition("clip_uploads.finalize_lease_seconds", "Clip uploads", "How long one finalizing attempt may run (seconds)",
               "Assembling a large recording is claimed by one request for this long. Another request may take it over only after it expires, and the first can then no longer change the upload. Applies to the next upload.",
               "int", lambda s: 600, 60, 3600),
    Definition("clip_exports.max_clips", "Clip exports", "Most clips in one ZIP",
               "Selecting more than this is refused with a message to download in two parts.", "int", lambda s: 20, 1, 50),
    Definition("clip_exports.max_mb", "Clip exports", "Largest ZIP (MB of clips)",
               "The selected clips together may not be larger than this. The ZIP is built on disk, so it needs this much free space plus the margin below.",
               "int", lambda s: 1000, 50, 20000),
    Definition("clip_exports.max_concurrent", "Clip exports", "ZIPs prepared at the same time",
               "Another request while this many are being prepared is told to try again in a moment. Each one reads its clips from disk, so keep it low.",
               "int", lambda s: 1, 1, 4),
    Definition("clip_exports.keep_minutes", "Clip exports", "Keep an unfetched ZIP for (minutes)",
               "A prepared ZIP is deleted as soon as it has been downloaded; one that is never fetched (or a failed build) is deleted after this long.",
               "int", lambda s: 30, 5, 1440),
    Definition("clip_exports.min_free_gb", "Clip exports", "Free disk space to leave (GB)",
               "A ZIP is not built if it would leave less than this free on the scratch disk.", "int", lambda s: 2, 1, 200),
    Definition("clips.accurate_transcription", "Clips", "Use the larger speech-to-text model",
               "On: the busy parts are transcribed with Whisper small.en, which mishears far less than base.en but takes about three times "
               "as long per minute of speech. Known non-English sources use an installed multilingual small/base model; missing multilingual models stop before selection. Unknown-language sources keep the configured model. No model is downloaded automatically.",
               "bool", lambda s: True),
    Definition("clips.signal_windows", "Clips", "Busy parts to transcribe",
               "How many busy parts of a long video are transcribed. More parts find more moments but take longer and use more AI calls.",
               "int", lambda s: 16, 1, 20),
    Definition("clips.signal_window_before", "Clips", "Seconds kept before a busy moment",
               "Setup shown before the peak, so a clip does not start mid-sentence.", "int", lambda s: 60, 10, 300),
    Definition("clips.signal_window_after", "Clips", "Seconds kept after a busy moment",
               "Reaction and payoff kept after the peak.", "int", lambda s: 90, 10, 300),
    Definition("clips.whisper_threads", "Clips", "CPU threads for transcription",
               "More threads transcribe faster but leave less for the website and other jobs. This machine has 4.", "int", lambda s: 4, 1, 8),
    Definition("clips.max_height", "Clips", "Highest video quality to download (pixels tall)",
               "1080 gives the sharpest clips; 720 downloads about half the data and finishes sooner but looks softer when cropped to vertical.",
               "int", lambda s: 1080, 360, 2160),
    Definition("clips.cache_days", "Clips", "Days to keep downloaded videos",
               "Downloads are kept so a retry or a second job on the same video does not download it again. Each can be several GB.",
               "int", lambda s: 7, 1, 60),
    Definition("clips.signal_fetch_timeout_seconds", "Clips", "Time allowed for viewer signals (seconds)",
               "Total time for optional YouTube comments, captions and chat lookup. When it expires, use audio and spread windows instead.",
               "int", lambda s: 90, 10, 600),
    Definition("clips.analysis_window_max_chars", "Clips", "Transcript per AI call (characters)",
               "Neighbouring parts of a long video share one AI call while they fit this size. Larger means fewer calls; the runner refuses a whole request above 48,000.",
               "int", lambda s: 24_000, 4_000, 40_000),
    Definition("clips.early_previews", "Clips", "Show early clip previews",
               "Opt in to one provisional preview while later transcript windows are still being analysed. Final choices may differ; previews cannot be published.",
               "bool", lambda s: False),
    Definition("clips.early_preview_seconds", "Clips", "Longest early preview (seconds)",
               "Limit the provisional render made during analysis. This does not change final clip length or the AI allowance.",
               "int", lambda s: 15, 3, 60),
    Definition("clips.inspect_timeout_seconds", "Clips", "Time allowed to look up a video (seconds)",
               "How long the first check of a link may take before the job fails. Raise it on a slow connection.",
               "int", lambda s: int(s.pipeline.source_clips.timeout_seconds), 5, 600),
    Definition("clips.edit_min_seconds", "Clips", "Shortest edited clip (seconds)",
               "Edits shorter than this are refused at submission and worker execution.",
               "int", lambda s: 3, 3, 180),
    Definition("clips.edit_max_seconds", "Clips", "Longest edited clip (seconds)",
               "Total duration of all retained source ranges. Checked again before rendering.",
               "int", lambda s: 180, 3, 180),
    Definition("clips.edit_cooldown_seconds", "Clips", "Wait between clip renders (seconds)",
               "One pending edit per clip; after a render request, wait this long before admitting another. Repeating the same request returns its existing revision.",
               "int", lambda s: 60, 0, 3600),
    Definition("clips.qa_min_seconds", "Clips", "Shortest delivery clip (seconds)",
               "Quality review rejects clips shorter than this. Applies at the next clip quality check.",
               "int", lambda s: 3, 3, 30),
    Definition("clips.qa_timeout_seconds", "Clips", "Time allowed for clip quality checks (seconds)",
               "Total time for probing, full decoding and loudness measurement. Applies at the next quality check.",
               "int", lambda s: 180, 10, 1800),
    Definition("clips.qa_sync_tolerance_ms", "Clips", "Audio/video sync tolerance (milliseconds)",
               "Largest allowed difference in stream start or end times. Applies at the next quality check.",
               "int", lambda s: 250, 0, 2000),
    Definition("speech.chunk_chars", "Voice (all videos)", "Longest piece of text spoken in one go (characters)",
               "Every video voice (Story, Kahani, Docu) splits long text into pieces of at most this many characters at sentence ends, and joins "
               "very short sentences together. The Kokoro voice is clearest at about 100-200 tokens (roughly 300-400 characters): it rushes and "
               "drifts on longer text and is weak on fragments of a few words. Smaller values give steadier pace but more joins; larger values "
               "risk rushing. Applies to the next voice-over.", "int", lambda s: 400, 200, 600),
    Definition("kahani.reel_delivery", "Kahani Shorts", "Default audio for Kahani Shorts: reel delivery (tight timing, drone bed, sound effects, closing boom)",
               "On (default): every Kahani Short that does not choose its own audio uses the reel delivery: lines run almost back to back (about 0.1 s between lines, "
               "0.25 s between scenes instead of 0.3 and 0.55), a low synthesized drone replaces the chord-and-pluck bed (a little louder under the voice, still ducked), "
               "quiet licensed sound effects land on the story's beats (an impact on a flash, a whoosh on a flight, a sparkle on petals), and the Short ends with the music "
               "fading out, a beat of true silence, then one deep boom. Modelled on a reference reel. Off: the standard delivery. A generation or a batch short can still "
               "choose 'reel' or 'standard' for itself (Studio audio style; `audio_delivery:` in a batch plan). Applies to the next Short.", "bool", lambda s: True),
    Definition("kahani.cutout_art", "Kahani Shorts", "Draw Kahani Shorts from the cast-library art when it has every character",
               "On (default): when a cast library under data/art (the Ramayana and Mahabharata libraries) has art for every character of the plan, the Short is drawn from that art "
               "(the painted cut-out look, 720x1280 at 24 fps, with picture checks that stop a wrong picture before it renders). A plan with any character missing from the libraries "
               "keeps the HyperFrames SVG look. Off: always the HyperFrames look. Applies to the next Short.", "bool", lambda s: True),
    Definition("kahani.emphasis_strength", "Kahani Shorts", "Word stress strength on the local voice (percent)",
               "How strongly the local voice leans on the question word and key words (a pitch accent that rises and falls over the word, plus a little more level): 100 is the standard "
               "(about 1.4 semitones and 2 dB; 2 semitones for a question word), 0 turns it off, 200 doubles it. Only the reel delivery uses it, and only the local Kokoro voice: a Google voice "
               "stresses words by itself. Applies to the next Short; listen before raising it.", "int", lambda s: 100, 0, 200),
    Definition("story.reel_bed", "Story Shorts", "Use the reel drone bed under Story voice-overs",
               "Off (default): the mood-varied synthesized bed. On: the same low synthesized drone the Kahani reel delivery uses (modelled on a reference reel; "
               "nothing is recorded, so no licence applies), still ducked under the voice. Only a Story Short with the synthesized bed changes: a track you "
               "chose or a silent bed stays as chosen. The closing boom is not part of this switch because it lengthens the picture. "
               "Applies to the next Short; listen before leaving it on.", "bool", lambda s: False),
    Definition("kahani.alignment_medium_model", "Kahani Shorts", "Use the larger Hindi timing model",
               "On: Hindi word timing uses Whisper medium, which places words more exactly but needs about 1.5 GB of memory and takes about three "
               "times as long as the default (small). Off: small. Applies to the next Short; English jobs are not affected.",
               "bool", lambda s: False),
    Definition("kahani.alignment_threads", "Kahani Shorts", "CPU threads for Hindi word timing",
               "More threads finish sooner but leave less for the website and other jobs. This machine has 4. Applies to the next Short.",
               "int", lambda s: 2, 1, 4),
    Definition("kahani.alignment_timeout_seconds", "Kahani Shorts", "Time allowed for Hindi word timing (seconds)",
               "Whole-Short budget. Lines not timed when it runs out use the letter-weight estimate and the render notes say so. "
               "Applies to the next Short.", "int", lambda s: 600, 60, 3600),
    Definition("kahani.render_timeout_seconds", "Kahani Shorts", "Time allowed to draw one Short (seconds)",
               "How long the HyperFrames render of one kahani Short may run before it is stopped and retried. A 50-second Short takes about "
               "5-12 minutes on this machine depending on its load. Applies to the next Short.", "int", lambda s: 1800, 120, 7200),
    Definition("illustrated.max_images", "Illustrated Cuts Shorts", "Most new pictures drawn for one Short",
               "Upper limit on image-generation calls for one Illustrated Cuts Short (one picture per scene). Pictures already in "
               "data/illustrated-stills/<job id>/ are reused and not counted. A plan with more scenes than this stops with a clear "
               "message instead of drawing without a limit. Applies to the next Short.", "int", lambda s: 10, 1, 30),
    Definition("tech_short.brand", "Tech Shorts", "Channel name shown at the top of tech Shorts",
               "The label before the topic in the top-left tag, for example PROTOTECH · WEB SECURITY. A spec's own `brand` wins over this. Applies to the next tech Short render.",
               "text", lambda s: "ProtoTech", 1, 24),
    Definition("dashboard.host_data_path", "Dashboard", "Folder of the data directory on the server",
               "Used to show the full server path of a video (and an scp command) in the video window, because the dashboard runs in a container that sees the data folder as /app/data. "
               "Normally set automatically: compose passes this checkout's data folder as TUBEFORGE_HOST_DATA_PATH. Override it only if the dashboard shows the wrong path.", "text", lambda s: os.environ.get("TUBEFORGE_HOST_DATA_PATH") or "data", 1, 300),
    Definition("dashboard.ssh_target", "Dashboard", "SSH login shown in the scp command",
               "The part before the colon in the scp command shown under a video, for example user@server or an SSH config alias.", "text", lambda s: "ua", 1, 120),
    Definition("google_tts.enabled", "Google voice (paid, optional)", "Use the Google voice for kahani Shorts",
               "Off (default): narration uses the local Kokoro voice, which is free. On: a kahani Short asks Google Cloud Text-to-Speech first, sentence by sentence, "
               "and falls back to Kokoro (with a note) when the key is missing, Google fails or the monthly limit below is reached. Needs GOOGLE_TTS_API_KEY in .env. Applies to the next Short.",
               "bool", lambda s: False),
    Definition("voice.local_fallback", "Google voice (paid, optional)", "Fall back to the local Kokoro voice when Google fails",
               "Off (default, operator decision 8 Dec 2026): when Google cannot voice a sentence (no key, the monthly limit, an API error) the render stops with the reason, "
               "because local narration is not good enough to upload. On: the rest of the video is voiced with Kokoro and the review shows a note. Applies to the next render.",
               "bool", lambda s: False),
    Definition("google_tts.monthly_char_cap", "Google voice (paid, optional)", "Most characters sent to Google per month",
               "Counts the text plus the speaking-style line of every billed call; cached repeats are free and not counted. When the next call would pass this limit it is refused and Kokoro "
               "is used, never a silent bill. Applies to the next call.", "int", lambda s: 20_000, 0, 5_000_000),
    Definition("elevenlabs_tts.monthly_char_cap", "ElevenLabs voice (paid, optional)", "Most characters sent to ElevenLabs per month",
               "Counts the characters of every billed call (the text only); cached repeats are free and not counted. When the next call would pass this limit it is refused "
               "before it is sent, never a silent bill. Applies to the next call.", "int", lambda s: 10_000, 0, 5_000_000),
    Definition("database.busy_timeout_ms", "Database", "Longest wait for the database lock (milliseconds)",
               "How long a request or worker waits for another writer to finish before it fails with 'database is locked'. A busy or starved host can hold the lock longer than "
               "the old 5000 ms, which showed up as 'Internal Server Error' on Connect YouTube/Instagram and as a crashed worker. Applies to new database connections "
               "(after a restart of each service).", "int", lambda s: 30_000, 1_000, 120_000),
    Definition("worker.retry_base_seconds", "Retries", "First wait before a retry (seconds)",
               "After a temporary failure the worker waits this long, then twice as long each time, up to the cap below.",
               "int", lambda s: s.worker.retry_base_seconds, 1, 3600),
    Definition("worker.retry_max_seconds", "Retries", "Longest wait between retries (seconds)",
               "The cap on the retry wait.", "int", lambda s: s.worker.retry_max_seconds, 1, 86_400),
    Definition("worker.max_attempts", "Retries", "Worker retries for temporary failures",
               "How many times the worker re-runs a stage after a temporary failure (runner down, timeout, "
               "reservation expired) before the job fails.", "int", lambda s: s.worker.max_attempts, 1, 20),
    Definition("website.publishing_enabled", "ProtoTech website", "Enable publishing companion content to prototech-content",
               "Off (default): companion articles, lab configs, quizzes, and course manifest updates are generated and validated locally only. "
               "On: allows committing validated bundles to a verified local prototech-content checkout.", "bool", lambda s: False),
    Definition("website.repo_path", "ProtoTech website", "Local path to the prototech-content repository",
               "Path to a local checkout of prototech-content containing AGENTS.md, CONTENT_PUBLISHING_GUIDE.md, schemas, and the lab component registry. "
               "Leave blank while working offline with the provisional contract.", "text", lambda s: "", 0, 300),
    Definition("website.target_branch", "ProtoTech website", "Target branch in prototech-content",
               "Git branch where validated website content commits are created.", "text", lambda s: "main", 1, 80),
    Definition("website.export_dir", "ProtoTech website", "Local website content export directory",
               "Directory inside the checkout where local companion content bundles and publish state ledgers are saved.", "text", lambda s: "data/website-content", 1, 300),
    Definition("website.publish_mode", "ProtoTech website", "Website publishing mode (draft or auto)",
               "Use 'draft' to keep generated articles in draft status until reviewed, or 'auto' to allow ready-to-publish episodes once YouTube metadata is attached.", "text", lambda s: "draft", 1, 20),
    Definition("website.require_approval", "ProtoTech website", "Require manual operator approval before website publishing",
               "On (default): website publishing refuses to commit or push without an explicit operator approval identifier.", "bool", lambda s: True),
    Definition("website.max_retries", "ProtoTech website", "Maximum website publish retries per episode",
               "How many times a failed prototech-content publish may be retried without regenerating the video.", "int", lambda s: 3, 1, 10),
    Definition("website.base_url", "ProtoTech website", "ProtoTech public website base URL",
               "Canonical site base URL used to construct companion article and Learn course links.", "text", lambda s: "https://prototech.co.in", 8, 200),
)
BY_KEY = {definition.key: definition for definition in DEFINITIONS}


class SettingError(ValueError):
    """A setting name or value that is not allowed."""


def _coerce(definition: Definition, value: Any) -> Any:
    if definition.kind == "bool":
        if isinstance(value, bool):
            return value
        raise SettingError(f"{definition.label} must be true or false")
    if definition.kind == "text":
        if not isinstance(value, str) or not definition.minimum <= len(value.strip()) <= definition.maximum or any(ord(c) < 32 for c in value):
            raise SettingError(f"{definition.label} must be {definition.minimum} to {definition.maximum} characters of plain text")
        return value.strip()
    if isinstance(value, bool) or not isinstance(value, int):
        raise SettingError(f"{definition.label} must be a whole number")
    if definition.minimum is not None and value < definition.minimum or definition.maximum is not None and value > definition.maximum:
        raise SettingError(f"{definition.label} must be between {definition.minimum} and {definition.maximum}")
    return value


class RuntimeSettings:
    def __init__(self, path: Path | str | None = None) -> None:
        self.path = Path(path) if path else DEFAULT_PATH
        self._lock = threading.Lock()
        self._cache: tuple[float, dict] | None = None

    # -- reading ---------------------------------------------------------------------------------
    def _load(self) -> dict:
        try:
            stamp = self.path.stat().st_mtime_ns
        except OSError:
            return {"values": {}, "meta": {}, "audit": []}
        if self._cache and self._cache[0] == stamp:
            return self._cache[1]
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {"values": {}, "meta": {}, "audit": []}  # an unreadable file never blocks a job; defaults apply
        data.setdefault("values", {}), data.setdefault("meta", {}), data.setdefault("audit", [])
        self._cache = (stamp, data)
        return data

    def value(self, key: str, default: Any) -> Any:
        """The operator's override when it is valid, otherwise ``default``."""
        definition = BY_KEY.get(key)
        stored = self._load()["values"].get(key)
        if definition is None or stored is None:
            return default
        try:
            return _coerce(definition, stored)
        except SettingError:
            return default

    def snapshot(self, settings: Any) -> list[dict]:
        data = self._load()
        rows = []
        for definition in DEFINITIONS:
            default = definition.default(settings)
            overridden = definition.key in data["values"]
            meta = data["meta"].get(definition.key, {})
            rows.append({
                "key": definition.key, "group": definition.group, "label": definition.label, "help": definition.help,
                "kind": definition.kind, "minimum": definition.minimum, "maximum": definition.maximum,
                "default": default, "value": self.value(definition.key, default), "overridden": overridden,
                "updated_at": meta.get("updated_at"), "updated_by": meta.get("updated_by"),
            })
        return rows

    def audit(self, limit: int = 20) -> list[dict]:
        return list(reversed(self._load()["audit"][-limit:]))

    # -- writing ---------------------------------------------------------------------------------
    def _write(self, data: dict) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix(".tmp")
        temporary.write_text(json.dumps(data, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(temporary, self.path)  # atomic: the worker never reads half a file
        self._cache = None

    def update(self, key: str, value: Any, actor: str, settings: Any) -> dict:
        definition = BY_KEY.get(key)
        if definition is None:
            raise SettingError(f"unknown setting: {key}")
        value = _coerce(definition, value)
        with self._lock:
            data = self._load()
            data = {"values": dict(data["values"]), "meta": dict(data["meta"]), "audit": list(data["audit"])}
            old = data["values"].get(key, definition.default(settings))
            now = datetime.now(UTC).isoformat(timespec="seconds")
            data["values"][key] = value
            data["meta"][key] = {"updated_at": now, "updated_by": actor}
            data["audit"] = (data["audit"] + [{"at": now, "by": actor, "key": key, "old": old, "new": value}])[-AUDIT_LIMIT:]
            self._write(data)
        return next(row for row in self.snapshot(settings) if row["key"] == key)

    def reset(self, key: str, actor: str, settings: Any) -> dict:
        definition = BY_KEY.get(key)
        if definition is None:
            raise SettingError(f"unknown setting: {key}")
        with self._lock:
            data = self._load()
            data = {"values": dict(data["values"]), "meta": dict(data["meta"]), "audit": list(data["audit"])}
            if key in data["values"]:
                now = datetime.now(UTC).isoformat(timespec="seconds")
                old = data["values"].pop(key)
                data["meta"].pop(key, None)
                data["audit"] = (data["audit"] + [{"at": now, "by": actor, "key": key, "old": old, "new": "default"}])[-AUDIT_LIMIT:]
                self._write(data)
        return next(row for row in self.snapshot(settings) if row["key"] == key)


_shared = RuntimeSettings()


def shared() -> RuntimeSettings:
    """The process-wide store (path from TUBEFORGE_RUNTIME_SETTINGS or data/config/runtime-settings.json)."""
    return _shared


def effective_max_prompt_chars(owner: str, configured: int, store: RuntimeSettings | None = None) -> int:
    """The prompt ceiling for a script owner: the operator's override, never above the Claude runner's own ceiling."""
    key = "prompt.max_chars_claude" if owner == "claude" else "prompt.max_chars_codex"
    value = (store or _shared).value(key, configured)
    return min(value, _claude_ceiling()) if owner == "claude" else value
