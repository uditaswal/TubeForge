# Live clipping completion — handoff

Done on `feat/clip-integration` (worktree `/home/uditaswal/docker/tubeforge/tubeforge-integration`), **not** on the reserved `feat/live-clipping-completion` branch: the user asked for one merged branch, so the work sits on top of the merged live lineage. Held for operator review; no merge, push, publication, paid call or shared-stack restart. Migration `20261125_0041` (single head).

## Stage status

| Stage | Status | Evidence |
|---|---|---|
| 1 Durable automatic moments | **IMPLEMENTED and tested** | `tests/test_live_durable_triggers.py` (7) + existing live suites |
| 2 Real Twitch chat reader | **IMPLEMENTED, protocol-fixture verified; real connection BLOCKED (no `chat:read` token)** | `tests/test_live_twitch_chat.py` (11) |
| 3 Real local speech and captioned moments | **Real speech trigger EXERCISED on real speech; captioned live moment through the worker NOT exercised** | `artifacts/review/live-completion/speech-evidence.json` |
| 4 Live interface | **IMPLEMENTED (status lines); signed-in screenshots NOT taken** | `live_clips_ui.py` syntax-checked only |

## Stage 1 — what changed

- New table `live_triggers` (unique per recording, kind and tenth of a second): an automatic trigger is stored in the same transaction that advances the analysis position (`LiveStore.advance_analysis`), so a crash repeats audio (found again, stored once) or loses nothing. States `pending → captured | merged | suppressed | failed`, settled once by compare-and-set (`resolve_trigger`). The post-roll hold now reads pending triggers from the database, so it survives a restart. The capture id is derived from the moment, so repeating the decision after a crash makes no second capture.
- Audio waiting for transcription is **not** counted as analysed in the stored position; this process keeps its own cursor so it does not re-feed those segments (my first version did, which duplicated audio and shifted phrase times; the real-FFmpeg reconnect test caught it). A restarted worker replays them.
- Finished (stopped/failed) recordings are still analysed until their stored position and pending triggers are settled, and their last short audio stretch is transcribed, so a moment right before a stream ends is not stranded.
- SQLite contention: `LiveStore.retrying` retries only lock/busy errors for `live_clips.db_retry_seconds` (new Setting, default 10) then raises `LiveBusy`; the analysis worker reports it on the recording ("analysis: delayed, the database is busy") instead of swallowing it, the capture worker leaves the capture queued, and a failing pass is reported as `failed` with its error type. Tests inject lock errors.
- Gaps: unchanged mechanism (`has_gap` on captures); not re-tested here.
- Not done: dedicated tests for disk pressure and pinned segments beyond the existing live suites; a stale-owner test for two analysis workers (settling is compare-and-set, covered by the double-settle test, but there is no second-process test).

## Stage 2 — Twitch chat

`live_clips/chat_twitch.py`. Protocol from Twitch's IRC documentation (read 26 Nov 2026): TLS `irc.chat.twitch.tv:6697`, login `PASS oauth:<token with chat:read>` and `NICK <login>`, `CAP REQ :twitch.tv/tags twitch.tv/commands`, `JOIN`. **The documentation describes no anonymous login, so none is attempted.** The token and login come from `TUBEFORGE_TWITCH_CHAT_TOKEN` / `TUBEFORGE_TWITCH_CHAT_LOGIN` on the recorder, are never stored, logged or shown (tests assert it is absent from status), and without them the source reports itself unavailable with the exact reason. Behaviour covered by fixtures: login sequence, PING→PONG with the same text, duplicate message ids counted once, RECONNECT and dropped connections reconnect with backoff and rejoin, bounded backlog (oldest dropped and counted), refused token stops cleanly as blocked (no reconnect loop), clean stop closes the connection, finished recordings' connections are pruned, one noisy user is not a crowd while 15 different users are. Only sender id and timestamp are kept, never message text. Kick stays unavailable. Chat time is mapped through the recording's `run_wall_start`/`run_media_base`; viewer-side latency is not corrected (the moment's pre-roll covers it). **No real Twitch connection was made.**

## Stage 3 — real local speech

`FasterWhisperTranscriber` now uses only an already-installed model (never downloads; `local_files_only`), resolves `TUBEFORGE_LIVE_WHISPER_MODEL` or the best installed one (here `base.en`), and says exactly what is missing otherwise ("faster-whisper is installed but no speech model is on this machine…"). Batches overlap by 3 s so a phrase cut at a batch edge is still heard. Real-speech run (`scripts/live_speech_check.py`): 60 s of real interview speech (not scripted), cut into 2-second TS segments like the recorder's, the real analysis worker with the real transcriber and a phrase taken from what was said (“amazing”): one trigger, stayed pending while the stream was "live" (post-roll hold), became exactly one capture after the stream stopped (interval 18.18–28.18 s); an independent second transcription of that interval finds the phrase at 24.66 s; the whole-pass time was 24.68 s; the trigger's own time was about 0.5 s earlier (VAD/context), well inside the 6 s pre-roll. Transcription took 186 s for the whole pass and 142 s through the worker on a loaded host. **Not exercised:** the captioned live moment through the adapter and worker with a raising AI transport, the heavy-lease interaction with a concurrent render on real media, and listening to a clip. `live_clips.captions` still defaults off.

## Stage 4 — interface

The recording status line now shows chat connection state (messages read, repeats ignored, backlog drops, reconnects), analysis trouble (delayed/failed with the reason), triggers waiting for transcription and triggers that could not be saved. Opt-in chat/speech controls already existed. No new control was added without an API. Not done: signed-in screenshots at 390/768/1440 px, and a polling/open-form check of the new lines.

## Settings

`live_clips.db_retry_seconds` (default 10, 1–120) is read at the point of use (`current_limits`) and documented in `docs/settings.md`; environment rows list the two Twitch variables (values never shown).

## Verification summary

New tests: durable triggers 7, Twitch chat 11, plus the existing live suites (`test_live_triggers` was also fixed: a constant test clock made the double-click rule merge unrelated moments, a failure that already existed on the original live branch at `d49f085`). After the last fix: `test_live_triggers.py` + `test_live_durable_triggers.py` 18 passed and `test_live_recorder.py` 3 passed (run alone). In the earlier 27-file run under heavy load two real-time FFmpeg live tests failed and pass alone; the whole suite was not re-run after the final fix. Unresolved: those two tests remain load-sensitive.
