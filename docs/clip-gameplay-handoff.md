# Gameplay and facecam layouts — handoff

Branch `feat/clip-gameplay-framing`, worktree `/home/uditaswal/docker/tubeforge/tubeforge-gameplay`. **Not merged, not pushed.**

- **Base:** `8c4e93cbe27657552ea8913af3e61dd4c4c04080` (exact). Commits on top: see `git log` (feature `244afed`, tuning/tests/docs `78e6dd3`, and the final commit that adds the detector fix and this document).
- **Schema:** no migration added; head unchanged (`20261124_0039`). Reserved 0037–0041 untouched.

## Status

| Stage | Status | Evidence |
|---|---|---|
| 1 Framing contract (`gameplay` framing + `framing_spec`, validators, identity, defaults unchanged) | **VERIFIED** | `tests/test_gameplay_framing.py`, `tests/test_gameplay_api.py` |
| 2 Conservative local camera proposals | **VERIFIED on controlled composites with the real YuNet detector**; **IMPLEMENTED, not verified on real gaming footage** (none retained on this host) | `tests/test_gameplay_camera.py` (stub detector), real-detector table below |
| 3 Composition (camera panel, gameplay fit, captions/hook gutters) in the real render | **VERIFIED** through the real leased worker, frames inspected, QA passed | contact sheets, `evidence.json` |
| 4 Editor controls | **VERIFIED** signed in at 390/768/1440 px (keyboard, states, no sideways scroll, no console errors) | `artifacts/review/clip-gameplay/editor-gameplay-*.png` |
| 5 Full workflow (clip two layout/crop → leased worker → preview → explicit selection; clip one + interrupt/resume) | **VERIFIED** on an isolated stack with a controlled source; the real YouTube download was not exercised (substituted, see below) | `e2e-*-evidence.json` |

All evidence sources are **controlled composites** (generated moving "game" with static HUD + a crop of a real person from a locally cached interview video as the camera feed, and that video's speech as the audio). They are not creator gaming footage and say nothing about specific games. I did not listen to the clips: loudness, true peak, A/V sync and full decode were measured (QA below) and the audio is the real speech of the source, but captions were checked visually only, against words transcribed locally (faster-whisper `base.en`) from that audio.

## What the creator gets

Clip editor → Framing → **Gameplay with camera view** shows a source-frame crop preview (when the source video is retained locally), a camera crop with keyboard operation (arrows move, Alt+arrows resize, plus four numeric fields and pointer drag), **Look for a camera** (local proposal, shown as a dashed box, never applied or overwriting the crop you placed), **Use the proposed crop**, **Reset crop**, a camera-panel on/off switch, "blur the camera area inside the gameplay view", and an explicit **Accept this layout**. Render uses only the accepted layout (an unaccepted or changed layout is flagged). A source without a camera uses the same layout with the panel off. When the source video is not retained (audio-only analysis) the panel says so and still allows the no-camera layout. Rendering never selects or approves anything; selection stays the existing explicit step.

## Contract (`domain/clip_edits.py`)

- `ClipEdit.framing`: `auto | center | reaction | gameplay`; `framing_spec: GameplayFraming | None`, required iff `gameplay`, forbidden otherwise. **`reaction` stays refused at the API** (automatic framing already uses the reaction layout when it detects one); the previous worker message "manual revision framing is not connected yet" is replaced by a supported-set check.
- `SourceRect{x,y,w,h}`: fractions of the **source** frame, origin top-left; strict finite floats, ≥ 4% wide/tall, inside the frame, rounded to 1/10 000 (equal crops → equal identity). `GameplayFraming{camera?, gameplay?, hide_camera_in_gameplay=true}`; `gameplay=None` means the whole frame; a camera covering > 60% of the gameplay view is rejected. Output positions are computed by the layout, never given by the spec.
- Serialization omits `framing_spec` when None, so every earlier edit hashes exactly as before (test: byte-identical JSON). The spec is part of the revision `request_key`, the stored `edit_json`, the worker segment and the engine's revision workspace identity.

## Detector (`clips/media/gameplay_camera.py`, local only, no model call, no downloaded weights)

Samples 12 frames across the edit ranges; needs the bundled YuNet model (else outcome `unavailable`; Haar is deliberately not used). Confident `camera` requires: a face in ≥ 80% of samples, stable position/size (a moving character fails), live pixel change inside the face (a static HUD portrait fails), a persistent straight border on every non-frame-edge side, a plausible rectangle (size, aspect, face share 10–65%). A static HUD edge that gives an implausible rectangle is ignored and the result becomes a pure estimate (a bug found by the borderless-camera test and fixed). Otherwise `possible` (estimate, partial presence 40–80%, several stable faces; confidence ≤ 0.6) or `no_camera` (with reasons). Constants are module-level and documented; they are validation thresholds, not run-stalling limits, so they are not on the Settings page.

Real-YuNet results on the composites (`artifacts/review/clip-gameplay/*.json`, normalized rectangles):

| Source | Outcome | Note |
|---|---|---|
| Webcam over gameplay, 1080p | `camera`, rect x .731 y .041 w .246 h .326 (truth .729/.037/.250/.333) | borders found on all four sides |
| Same, 720p | `camera`, same rect within 0.003 | resolution independent |
| Small off-centre camera (16% wide) | `camera`, rect matches truth | |
| Camera visible only the first half | `possible` ≤ 0.6, estimate that is too generous | flagged "may disappear" |
| Scoreboard + **still** face portrait | `no_camera` ("never changes… HUD portrait") | real face model, static icon |
| Gameplay only | `no_camera` | |
| Face footage that cuts between people (clip-two range of the small-camera run) | `no_camera` ("moves around… like a game character") | conservative false negative |

## Composition (`clips/media/gameplay_layout.py`)

1080×1920: optional camera panel on top (camera crop scaled to 1080 wide, height clamped 360–720, otherwise fitted over a blurred copy, never stretched), then the gameplay region fitted without stretching over a blurred enlarged copy, kept 320 px shorter than its area. The hook is centred in the gutter between camera and game (`hook_center_y`), captions in the gutter below (`caption_y`), both through the existing caption machinery (`position_y_override`, `hook_center_y`). Camera area inside the gameplay view is blurred by default so the face is not shown twice. The render plan (`gameplay_plan`: source rectangles in pixels, panel sizes, game-view and gutter positions, accepted spec) is recorded in the render's layout report and the decisions log. Audio normalization, exact ranges, QA, cancellation and promotion are the unchanged engine paths.

## Shared / narrow edits (all other files untouched)

- `domain/clip_edits.py` — `SourceRect`, `GameplayFraming`, `ClipEdit.framing_spec`, `gameplay` literal, serializer that omits an unset spec.
- `api/clip_editor.py` — allow `gameplay` (refuse `reaction`), register the two helper routes.
- `api/clip_editor_ui.py` — Gameplay option and panel (`gameplayPanel`), spec in the submitted edit.
- `clips/video_utils.py` — `framing_spec` argument and the `gameplay` plan branch in `create_optimized_clip`.
- `clips/services/video_service.py` — pass `framing_mode="gameplay"` + `framing_spec` from the segment.
- `pipeline/clip_revision_runs.py` — carry `framing_spec` into the segment; supported-set check.
- New: `clips/media/gameplay_camera.py`, `clips/media/gameplay_layout.py`, `api/clip_gameplay.py` (`GET …/clips/{name}/source-frame`, `POST …/clips/{name}/camera-detection`; read-only, authenticated, no model call), `pipeline/clip_gameplay.py` (lazy gateway; imports OpenCV only when called). **Deviation to note for the primary:** the AGENTS rule says engine access goes through `pipeline/clip_runs.py`; `clip_runs.py` is outside my edit list, so the gameplay gateway is its own small module — fold it in if you prefer. Also `docs/clips.md` gained a "Gameplay layout" section; `scripts/` gained four evidence tools (`make_gameplay_fixtures.py`, `gameplay_workflow_check.py`, `gameplay_ui_shots.py`, `gameplay_direct_renders.py`).
- Not touched: `youtube_source.py`, `youtube_proxy.py`, `revision_source.py`, `analysis_windows.py`, `ai.py`, runner/protocol/budget code, `clip_selection.py`, `clip_review.py`, worker/lease code, HANDOFF.

## Tests

- New: `test_gameplay_camera.py` (11, generated frames + stub detector: webcam, resolution independence, small off-centre, scoreboard/HUD portrait/moving character → none, disappearance, borderless estimate, size change, sampling), `test_gameplay_framing.py` (23: contract, backwards-compatible serialization, distinct identity per crop, idempotent repeat, spec reaches worker inputs, layout geometry, real FFmpeg composition with pixel checks, hide/show camera in game view), `test_gameplay_api.py` (12: auth, audio-only message, retained-source frame + truthful no-camera, bad/out-of-bounds specs 422, `reaction` refused, stale base 409, accepted spec stored and idempotent, original final bytes unchanged, **the AI transport raises on any access** and never did).
- Affected existing suites, run after the final code change: the three new files plus `test_clip_editor_api`, `test_clip_revision_selection`, `test_clip_edit_admission`, `test_clip_revision_worker`, `test_clip_revision_source`, `test_clips_boundary`, `test_clips_api`, and `tests/clips/` reaction/reframing/scene-context/overlap/boundaries/offsets/video-utils → **220 passed** (15 min). Existing auto/center fixtures pass unchanged. The wider `tests/clips` and full suites were not run.
- Isolated workflow runs (`scripts/gameplay_workflow_check.py`, own DB/artifact root/cache, real API + real worker + real engine + FFmpeg; the AI transport replaced by one that raises): evidence in `artifacts/review/clip-gameplay/e2e-webcam-evidence.json` and `e2e-small-camera-evidence.json`. Substituted, read-only inputs only: the source "download" returns the composite (time-mapped like a partial download) and the saved words come from local faster-whisper.

## Evidence from the webcam run (clip two, camera, then clip one, no camera)

- Detection on the retained source for clip two: `possible`, confidence 0.6, presence 67%, rect x .731 y .041 w .246 h .326; I accepted it unchanged. Render through the leased worker: 282 s (loaded host, 1080p, real captions), `final_ready`, 1080×1920 30 fps 24.0 s; QA (`qa_check.py` on the revision job folder): checksum, streams, geometry, frame rate, duration, sync, full decode, loudness −14.05 LUFS, true peak −3.64 dBTP all **PASS**.
- Repeated identical admission returned the same revision (201, `same_id`). Selection through the existing path: 200, `review_required: true`, the source job returned to `publication_approval_required` after its own metadata/thumbnail step, i.e. approval is needed anew.
- Clip one, no-camera layout, worker interrupted after the render stage then resumed: one revision, `final_ready` once, 22.1 s, QA PASS (−13.95 LUFS, −3.44 dBTP).
- Hashes: original clip files and the unselected sibling unchanged (`clip_001` `a3cf87a7…`, `clip_002` `16ac983b…` before and after); the on-disk original final is unchanged (`a3cf87a7…`); the registered final became the selected revision's bytes (`b1c69dc0…`) only after the explicit selection.
- Frames inspected (`render-clip-two-camera-sheet.png`, `render-clip-one-no-camera-sheet.png`, `direct-renders-contact-sheet.png`): camera panel on top, the camera region blurred inside the game view, hook in the gutter between them, captions in the lower gutter, no stretching; with no camera the game view sits upper-middle over a blurred fill with the hook above and captions below. The camera is upscaled (a 480 px feed shown 1080 px wide) and looks soft; the camera panel shows whatever the fixed crop covers when the subject leaves it. The small-camera run (`e2e-small-camera-evidence.json`) was refused by the detector (the interview cuts between people) so its render used the no-camera layout and QA was run only on the webcam run.
- Persistence: a new process opening the DB reloaded the accepted spec into the editor (camera left 73.1%, then nudged by keyboard to 70.1%).
- Timing: detection 9 s (loaded host, 12 seeks in a 140 s 1080p H.264 file); source frame preview is one FFmpeg seek.

## Unresolved / limits

- Not verified on real gaming footage or real games; detection is face-based, so face-less cameras (empty chair, mask, avatar), borderless cameras (only `possible`), several stable faces and cameras that cut between people are not confidently proposed. A camera that disappears mid-clip is flagged, not tracked; the crop is fixed for the whole clip. The `possible` estimate for a half-present camera was visibly too wide.
- Only the camera rectangle and its on/off/blur options are exposed; the `gameplay` rectangle exists in the contract (default whole frame) but is **not** in the editor, per "hide unfinished options".
- Source frames/detection need the source video retained in the shared cache (or an earlier job's youtube-cache); audio-only analyses have none (message shown). The editor uses the middle of the first range for the preview frame.
- The preview frame and detection call run ffmpeg/OpenCV in a thread-pool inside the web process and can take about a minute on a busy host; they are not under the worker's heavy-work lease (renders are).
- Optional game hint through creator guidance and the "captions avoid a gameplay HUD" analysis were not built.
- Real YouTube restoration of an actual long source (the primary's partial-download path) was not exercised; the harness substitutes it.

## Live clipping (separate assignment) — for the primary's queue

Complete as delivered and held for operator review: branch `feat/peakcut-live-clipping`, worktree `/home/uditaswal/docker/tubeforge/tubeforge-live-clipping`, head `d49f085` ("Live clipping handoff: final results…"), handoff `docs/clip-live-handoff.md`. Milestones 1–3 IMPLEMENTED; not verified: real Twitch/Kick providers, real speech recognition, real chat readers (not built), captions, the compose `recorder` service never started, publishing gates. Migration 0038 on that branch.
