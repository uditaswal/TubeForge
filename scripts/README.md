# Scripts index

Run these from the repository root. Most are developer tools and offline
checks, not production worker entry points. Production commands are in
[the operator guide](../readme.md) and
[the authenticated API guide](../docs/operations/api-workflow.md).

Nothing here is moved or renamed by this index. Scratch output goes to
`$HOME/tmp` or `data/tmp`; delete it with `scripts/safe_clean.py`
(see [data protection](../docs/data-protection.md)). Scripts marked **paid**
make a provider or model call and need the operator's go-ahead first (state
the provider, number of calls and cost). Heavy scripts are marked **heavy**:
run one at a time, through `scripts/with_disk_tmp.sh`, after checking memory
pressure (AGENTS.md).

## Reusable tools

These are the scripts to reach for first. Where a category has no script,
the table says so rather than pointing at an experiment.

| Need | Reusable script | Notes |
| --- | --- | --- |
| Voice lines | `speech_check.py` | Measures intelligibility of the shared voice path (synthesis plus Whisper). Production voice itself lives in `src/tubeforge/media/speech.py`; no script generates voice for a job. |
| `tts_lines.py` | Narration lines through a cached connector (Google Chirp 3 HD or ElevenLabs), modelled on `viral_proof/chirp3_lines.py`; each line is synthesized once per content hash. **paid** | Script JSON, output folder, `--provider` | `python3 scripts/tts_lines.py --provider google --script script.json --out DIR --lines 1 2` |
| Voice lines (cached) | `kahani_reference_stem.py` | Reassembles already-cached dry Kokoro lines without a model call. Fails if a line is missing; never synthesizes. |
| Video render | `kahani_render_plan.py` | Kahani plan to finished Short: Kokoro voice, forced alignment, mix, HyperFrames, mux. **heavy** |
| Video render | `kahani_render_cutout.py` | Kahani Short with the cut-out renderer, using the shared voice, timing, mix and finish. Local, no model API. |
| Video render | `illustrated_make.py` | One Illustrated Cuts Short from a plan JSON; `--stills codex` is **paid** (one Codex call per image). |
| Video render | `render_scene_fixture.py` | Renders an approved scene contract for visual review, with a six-tile contact sheet. Read the notes below. |
| Single frames | `kahani_still.py` | Previews frames of a Kahani plan without a video render. |
| Audio mix / master | `audio_profile.py` | Profiles a finished mix and compares it with the reference reel. |
| Audio mix / master | `audio_clarity_report.py` | Measures how clear a narrated mix is (loudness, voice clarity, optional Whisper). |
| Audio mix / master | `kahani_shorts_audio_check.py` | Renders the cached Rani dry stem through the Shorts master and measures it. **heavy** |
| Audio mix / master | `emphasis_demo.py` | A/B of word stress with and without the stress step; local, no picture render. |
| QA | `script_scorecard.py` | Heuristic script scorecard from `content_package.json`; offline; advisories never block. |
| QA | `check_word_annotation.py` | Gate for timing drift against independent audio-only word marks. |
| QA | `kahani_alignment_check.py` | Checks forced word starts against the voice stem's own energy onsets. |
| QA | `check_design.py` | Checks the design tokens and stylesheets for mistakes; standard library only. |
| QA | `check_runners.py` | Shows whether each host writer runner runs the same prompt as the worker; no model call. |
| Video QA | `.agents/skills/om-video-quality/qa_check.py` | Not in `scripts/`. AGENTS.md requires it after viewing a contact sheet of the frames. |
| Hosting results on a port | none | No script in `scripts/`. AGENTS.md ("Showing results to the operator") serves a symlink folder with `python3 -m http.server --bind 127.0.0.1`. `local_tls_proxy.py` is the dashboard HTTPS front, not a results host. |
| Import into the dashboard | `import_videos.py` | Registers finished videos in Generations as read-only entries from a manifest. Guide: [importing videos](../docs/importing-videos.md). |
| Import into the dashboard | `kahani_import_review.py` | Puts a finished Kahani folder into Day review, unapproved. Run against the live database only on the operator's say-so, with the worker idle. |
| Import into the dashboard | `kahani_submit_plan.py` | Queues a Kahani plan that already exists; the worker renders it. The plan is checked first. |
| Music library | `music_library.py`, `save_audio.py` | Scan, tag and suggest tracks; register supplied music with no AI call. See [music library](../docs/music-library.md). |
| Stored art | `art_catalog.py`, `build_cast_library.py` | Find stored art before any image call; cut generated sheets into the cast library. |
| Image library | `asset_catalog.py` | Adds, lists, finds and marks images in `data/library/images/` (sha256-keyed, indexed in SQLite); no AI or stock call. The library's own guide is the docstring of the script (no separate doc yet). Example: `PYTHONPATH=src python3 scripts/asset_catalog.py list --limit 20` |

## Operations and developer tools

| Script | What it does | Inputs | Example |
| --- | --- | --- | --- |
| `code_graph.sh` | Queries or rebuilds the structural code graph of `src/tubeforge`; no model calls. | Symbol name or path pair | `scripts/code_graph.sh explain "PipelineOrchestrator"` |
| `restart_stack.sh` | Rebuilds and restarts the Compose stack and the Claude runner. | None; `--no-build` to restart only | `scripts/restart_stack.sh --no-build` |
| `stackctl.sh` | Chooses what the worker takes: clips, Shorts or all. | `clips`, `shorts`, `all`, `status` | `scripts/stackctl.sh status` |
| `run_claude_runner.sh` | Runs the user-level Claude script runner in the foreground. | Authenticated Claude CLI | `scripts/run_claude_runner.sh` |
| `deploy_codex_runner.sh` | Reinstalls the root-owned Codex runner from committed code (sudo). | Committed dev checkout | `scripts/deploy_codex_runner.sh` |
| `install_codex_user_runner.sh` | Installs the Codex runner as a user service (no sudo). | Codex login on this machine | `scripts/install_codex_user_runner.sh` |
| `with_disk_tmp.sh` | Runs any command with scratch files on disk, not the RAM-backed `/tmp`. | A command | `scripts/with_disk_tmp.sh python3 -m pytest -q tests/test_safe_clean.py` |
| `test_focused.sh` | Runs pytest on explicit test paths only; refuses `tests/`. | One or more `tests/...` paths | `scripts/test_focused.sh tests/test_safe_clean.py` |
| `test_offline_workflow.sh` | Fake-provider pipeline smoke against a running stack; approves local gates; never publishes. | Isolated stack, auth disabled | `scripts/test_offline_workflow.sh` |
| `test_script_config.sh` | Example invocation of the offline smoke helper. | Same as above | `scripts/test_script_config.sh` |
| `check_branch_name.sh` | Commit hook: rejects AI-tool branch names. | Git branch | run by the `.pre-commit-config.yaml` hook |
| `build_design_css.sh` | Builds the dashboard stylesheet from the Tailwind input and tokens. | Design tokens | `scripts/build_design_css.sh` |
| `fetch_design_fonts.py` | Downloads the IBM Plex subset into `src/tubeforge/assets/ui/` (network). | Network; font versions | `python3 scripts/fetch_design_fonts.py` |
| `tts_check.py` | Connection check for the Google Chirp 3 HD and ElevenLabs voice connectors; lists voices, models and quota only, no synthesis. | Provider keys in the environment (never printed) | `python3 scripts/tts_check.py --google` |
| `make_mascot.py` | Draws the TubeForge mascot sprite (original art). | Optional output path | `python3 scripts/make_mascot.py` |
| `screenshot_design_guide.py` | Screenshots `design/guide.html` at phone, tablet and desktop widths. | Optional component id | `python3 scripts/screenshot_design_guide.py button` |
| `local_tls_proxy.py` | Loopback HTTPS front for the dashboard, so Meta accepts an https redirect URI. | Self-signed cert under `data/run/tls` | `python3 scripts/local_tls_proxy.py` |
| `codex_overnight.sh` | Historical autonomous supervisor; needs `OVERNIGHT_MISSION.md`. Not for validation. | Mission file | not used by default |
| `run_codex_overnight.sh` | Historical development runner using `docs/HANDOFF.md`. Not used for production. | `docs/HANDOFF.md` | `bash scripts/run_codex_overnight.sh` (do not run to validate cleanup) |
| `safe_clean.py` | Deletes scratch paths only; dry run by default; refuses protected data and symlinks. | Paths under `$HOME/tmp`, `data/tmp`, `data/scratch` | `python3 scripts/safe_clean.py ~/tmp/old --yes` |

## Media, render and speech tools

| Script | What it does | Inputs | Example |
| --- | --- | --- | --- |
| `docu_make.py` | Illustrated documentary: `prompt`, `plan`, `check`, `images`, `render`. `plan` and some `images` providers are **paid**. | Topic, plan JSON | `python3 scripts/docu_make.py prompt "topic"` |
| `dharma_reel_render.py` | Renders the drawn version of a Dharma Darpan reel from `reels/dharma-darpan/src` with HyperFrames, muxed with an earlier `docu_make` mix. **heavy** | Output of `docu_make.py render` | `scripts/with_disk_tmp.sh python3 scripts/dharma_reel_render.py --run data/docu/dharma01 --out …` |
| `illustrated_stills.py` | Host-side picture maker for Illustrated Cuts jobs; Codex per image is **paid**. | Job id, approved image count | `python3 scripts/illustrated_stills.py --list` |
| `kahani_hf_spike.py` | T4 spike: renders a reel scene in HyperFrames and compares it with the Remotion reel. **heavy** | Reel video, Node paths | see its docstring |
| `kahani_live_t11.py` | T11: asks the Claude runner for one Kahani plan. One **paid** live call. | Runner socket, sources JSON | `python3 scripts/kahani_live_t11.py --socket <sock> --sources s.json --out dir` |
| `benchmark_design_tokens.py` | Renders seven synthetic token fixtures; no narration, no publish. | None | `python3 scripts/benchmark_design_tokens.py` |
| `benchmark_portrait_editor.py` | Renders labelled synthetic vertical editor fixtures. | None | `PYTHONPATH=src python3 scripts/benchmark_portrait_editor.py` |
| `benchmark_php_m4.py` | Local-only benchmark of an approved PHP narration revision into a separate review folder. | Preserved parent job | see its docstring |
| `benchmark_reference_motion_speech.py` | Offline visual comparison using the accepted captured speech; unapproved overlay. | Captured speech | see its docstring |
| `benchmark_story_short.py` | Local Story comparison from captured, reviewed speech; `--resume` reuses hashed inputs. | Captured speech, cited URLs | see its docstring |
| `video_quality_smoke.py` | Renders a local test video from a reviewed reference topic. Fixture evidence only. | Fresh output directory | see its docstring |
| `speech_check.py` | Synthesizes test sentences and transcribes them with Whisper; `--run mode:voice:speed`. Also in the reusable table. | Output folder, runs | `PYTHONPATH=src python3 scripts/speech_check.py --out ~/tmp/speech-check --run prepared-chunked:af_bella:1.0` |

## QA and audit tools

| Script | What it does | Inputs | Example |
| --- | --- | --- | --- |
| `check_word_annotation.py` | Compares independent audio-only word marks with a scene's timing; fails on drift. | Annotation, candidate, render manifest, WAV/MP4 | see the notes below |
| `kahani_alignment_check.py` | T7 evidence: word starts against the voice stem's energy onsets. | Short folder | `PYTHONPATH=src python3 scripts/kahani_alignment_check.py <short dir> --json out.json` |
| `audio_profile.py` | Profiles a mix against `docs/reference-audio-profile.json`. | Mix WAV | `python3 scripts/audio_profile.py mix.wav --words 148` |
| `audio_clarity_report.py` | Clarity metrics for a narrated mix; Whisper step needs about 1 GB RAM. | Mix, voice, script | `PYTHONPATH=src .venv-benchmark/bin/python scripts/audio_clarity_report.py mix.wav --voice voice.wav --script script.json` |
| `emphasis_demo.py` | Word-stress A/B with measured pitch and level for each stressed word. | Content package, voice | `PYTHONPATH=src python3 scripts/emphasis_demo.py --package p.json --voice hf_beta --out dir` |
| `script_scorecard.py` | Heuristic scorecard for script files. Offline. | `content_package.json` files | `PYTHONPATH=src python3 scripts/script_scorecard.py data/artifacts/<job>/content_package.json` |
| `check_design.py` | Checks design tokens and CSS for mistakes. Exit 0 when clean. | None | `python3 scripts/check_design.py` |
| `check_runners.py` | Compares runner `prompt_sha256` values with the worker; exit 1 when stale. | Runner sockets | `PYTHONPATH=src python3 scripts/check_runners.py` |
| `render_scene_fixture.py` | See the notes below. | `--database`, `--job-id`, fixture | see the notes below |

## Clips, Kahani and browser checks

These use an isolated stack or a retained source. They are not part of the test
suite and they write only to their own output directories.

| Script | What it does | Inputs | Example |
| --- | --- | --- | --- |
| `upload_workflow_check.py` | Recording, interrupted upload, restart, render, saved-word edit and selection on an isolated stack. | Video with speech, output dir | `python3 scripts/upload_workflow_check.py in.mp4 out/` |
| `gameplay_workflow_check.py` | End-to-end gameplay layout check on a retained source, real API, worker and FFmpeg. | Composite video, output dir | `python3 scripts/gameplay_workflow_check.py composite.mp4 out/ camera` |
| `gameplay_direct_renders.py` | Runs the real gameplay detector and renders a few seconds of composition. | Source video, output dir | `python3 scripts/gameplay_direct_renders.py src.mp4 out/ 5` |
| `make_gameplay_fixtures.py` | Builds controlled composites for gameplay checks (generated gameplay, real face crop). | Face video, offset, output dir | `python3 scripts/make_gameplay_fixtures.py face.mp4 30 out/` |
| `gameplay_ui_shots.py` | Signed-in screenshots of the gameplay editor from a `gameplay_workflow_check` directory. | Check directory | see its docstring |
| `combined_ui_shots.py` | Signed-in screenshots of the combined Clips workflow at 390/768/1440 px. | Check directory from `upload_workflow_check.py` | see its docstring |
| `live_speech_check.py` | Real local speech trigger on a cached interview segment, through the real analysis worker. | Video, offset, output dir | `python3 scripts/live_speech_check.py v.mp4 120 out/ 30` |

## Experiments

`viral_proof/` holds one-off proof renders for named videos. They are not
reusable as-is: they write scratch files under `~/tmp`, several read
folders under `data/proofs/` (see [data protection](../docs/data-protection.md)),
and the Google and Gemini steps are **paid**. Copy an idea from them into a
reusable script only after it has been reviewed.

| Script | What it does | Paid? |
| --- | --- | --- |
| `viral_proof/01_voice.py` | Hindi narration through the shared Kokoro stage (local). | No |
| `viral_proof/02_audio.py`, `02b_audio_dynamic_bed.py` | Music bed, ambience, cues and mastering for the first proof. | No |
| `viral_proof/03_video.py` | Still-per-beat video with captions, muxed with the audio. | No |
| `viral_proof/v2_01_voice.py`, `v2_02_audio.py`, `v2_03_video.py` | Second proof: same steps with different pacing and beat stills. | No |
| `viral_proof/v3_02_audio.py`, `v3_03_video.py` | Third proof: about 2.4 s shots with hard cuts; writes `cuts.json`. | No |
| `viral_proof/chirp3_lines.py` | Hindi Chirp 3 HD lines through Google Cloud TTS, cached by content hash with sidecars. Reusable caching pattern. | **Yes** (Google TTS) |
| `viral_proof/v4_01_voice_chirp3.py` | Joins the cached Chirp 3 lines into `voice.npy`; sends nothing to Google. | No |
| `viral_proof/v4_01_voice_gemini.py` | Narration through Gemini TTS, one request per line, cached. | **Yes** (Gemini TTS) |
| `viral_proof/v4_02_audio.py` | Fourth proof audio bed, SFX and master; reads the operator's music intake. | No |
| `viral_proof/v4_03_video.py` | Fourth proof video; reads stills from `data/proofs/shantanu_v4/stills`. | No |

`reference_reels/` holds tools for reference reels that the operator downloaded
to `data/reference-reels/`. They are local analysis only. Run them with
`--dir <checkout>/data/reference-reels`.

| Script | What it does |
| --- | --- |
| `reference_reels/manifest.py` | Writes a read-only manifest of downloaded reels from their `.info.json` files. |
| `reference_reels/extract_audio.py` | Writes two WAV copies per reel into the reel's folder (`--run` to execute). |
| `reference_reels/frame_tile.py` | Builds 6x2 contact sheets (ffmpeg `tile`) for each reel; `--hook` for the opening. |
| `reference_reels/transcribe.py` | Sequential faster-whisper transcripts with word times; refuses when `MemAvailable` is under 1 GiB. **heavy** |
| `reference_reels/separate_bgm.py` | Separates background music from speech with demucs or spleeter; needs `--i-know-this-is-heavy`. **heavy** |
| `reference_reels/analyze_template.md` | Fill-in template for one reel's analysis: facts only, timestamps quoted, no copying of the reel's words, footage or music. |

## Notes on specific scripts

`render_scene_fixture.py` also requires `--database` and `--job-id`. It reads
the local TubeForge database to check the exact script approval and latest
recorded package/source hashes before rendering; a sidecar's own approval field
is never sufficient. It does not create a pipeline job or publish media.

For the timing audit, run `python3 scripts/check_word_annotation.py ANNOTATION.json
CANDIDATE.json RENDER-MANIFEST.json SCENE.wav SCENE.mp4 --candidate-origin-seconds SECONDS
--output AUDIT.json` after the reviewer exports marks. The tool checks the
annotation method, reviewer name, audio/video hashes, exact word labels and
ordinals, scene ID, the candidate/video hashes recorded in the render manifest,
and every boundary before computing drift. The origin is
required because production timing is job-global while the review audio is
scene-local; it must come from the scene's render timeline, never from a
guessed first-word timestamp. The command exits nonzero on a failed timing
threshold or invalid evidence. Keep the annotation and audit under ignored
local artifacts unless there is an explicit reason to version a redacted
fixture. No AI-generated or same-model word marks count as independent review.

`run_codex_overnight.sh` and `codex_overnight.sh` are development runners, not
production scripts. Neither should be invoked merely to validate repository
cleanup. Their output under `autonomous_logs/` and `.codex-overnight/` is
local-only.

**Paths.** Never write a literal `/home/<user>/...` path in code or config. Derive repository paths from the file (`Path(__file__).resolve().parents[N]`), per-user scratch from `Path.home()`, and give containers relative mounts plus env vars (compose sets `TUBEFORGE_HOST_DATA_PATH` from `${PWD}`). `tests/test_no_hardcoded_paths.py` enforces this for `src/`, `scripts/`, `config/` and top-level config files.
