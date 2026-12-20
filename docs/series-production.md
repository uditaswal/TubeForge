# Series production: one command per episode

How the six Mahabharata Shorts (episodes 1-6, Shantanu to Bhishma's vow) were made, so another AI model or a person can make episode 7 onward
without re-deriving anything. Code: `scripts/series/` (see its README first). Nothing here publishes.

**Status (6 Dec 2026):** IMPLEMENTED. The state of each episode is in `data/series/mahabharata/epNN/qa/report.json`. **Audio:** the operator listened to the six final mixes on 6 Dec and accepted them ("the audio sounds good"); QA itself measures loudness and caption timing only. Music is the Star Plus intake (operator statement of permission, not a verified licence): replacing it with licensed or original music is planned. The "animation" is camera motion on painted stills
(a depth-parallax camera: each painting gets a depth map so near figures slide against the background, plus a slow push), not character animation. No upload, scheduling or dashboard approval gate was used.

## What one episode is
8 narration lines (about 100-140 Devanagari words, 35-50 s) -> 7 painted stills -> a 1080x1920 Short with yellow Roman-Hinglish captions timed to
the spoken words, a music bed from the operator's Mahabharat intake tracks, cut sounds, a climax track, a closing theme, and two thumbnails.

## Folder layout (everything for an episode lives in one folder)
```
config/series/<series>/epNN.json        tracked copy of the spec (data/ is git-ignored)
config/mahabharata-art-style.json       art bible: style text, negative list, fixed character descriptions
data/series/<series>/epNN/
  episode.json                          the spec (copy from config/series/...)
  work/voice.npy voice.wav voice.json   narration, line start times, voice_end
  stills/<id>.png                       painted pictures (also recorded in the image library)
  work/video.mp4 cuts.json timeline.json video-filter.txt
  work/final.wav  final.mp4             mastered mix; final video
  thumb_1280x720.jpg thumb_1080x1920.jpg
  qa/report.json qa/contact.png         gates + contact sheet
  report.json run.log                   what ran, seconds, billed characters
```

## Spec fields (`episode.json`, validated by `scripts/series/episode_spec.py`)
`episode`, `title` (Devanagari), `source` (edition + section numbers), `lines` (Devanagari narration, no `[brackets]`), `captions` (one list of Roman
phrases per line; `|` breaks a display line; at most two display lines of at most 24 characters), `stills` (`id`, `lines` = which narration lines
it covers, `prompt` with `{shantanu}`-style character tokens, optional `crops`), `thumbnail` (`headline_devanagari`, `headline_roman`, `still_id`),
`music` (`bed`, `climax`, `end_theme` = unique substrings of titles in `data/music/mahabharata-intake/intake-catalog.json`), `cues`
(`{line, kind}`; kinds riser, boom, bell, impact, silence), optional `pronunciations`. Every line must be covered by exactly one still.

## Writing a script (the part that needs judgement)
1. Read the actual text first. These six come from K. M. Ganguli's public-domain translation, Adi Parva, Sambhava Parva, sections XCVI-C (96-100)
   on Project Gutenberg (eBook 15474). sacred-texts.com refuses automated fetches and Wikisource returned 404. Put the section numbers in `source`.
2. Where the text differs from popular retellings, follow the text: Ganga's condition is "do not interfere with me in anything I do, and never
   speak to me unkindly" (not "never question"); Devavrata gets the reason from the old minister after his father gives a general answer; the chief's
   first worry is a step-brother as rival, his second is Devavrata's own sons; the name Bhishma is given by the gods and Apsaras; the boon is that
   death comes only when he wishes.
3. Hook first: line 1 states the stake or the contradiction in one sentence; no greeting. Dignified storyteller Hindi: the operator rejected heavy
   Gen-Z slang. One or two questions per script at most. The last line sets up the next episode and ends "नेक्स्ट पार्ट में देखें" (spoken) and
   "Next part mein dekhe." (caption). Never say "part 2".
4. `hookscore.py` of yt-script scores English only and is not meaningful for Devanagari; judge hooks by reading them aloud.
5. Do not invent facts, quotes or motives; when the text is silent, stay silent. Record anything uncertain in `source`.

## Run it
All commands use `PYTHONPATH=src .venv-benchmark/bin/python`.
```sh
-m scripts.series.run_episode data/series/mahabharata/ep07 --plan             # what would run, nothing executes
-m scripts.series.run_episode data/series/mahabharata/ep07 --model <faster-whisper small snapshot dir>
-m scripts.series.run_episode data/series/mahabharata/ep07 --redo video       # set a stage's outputs aside (renamed, never deleted) and redo it
scripts/series/run_series.sh mahabharata 1 6                                  # unattended, one episode at a time
-m scripts.series.host_results mahabharata --index                            # review page: http://127.0.0.1:62070/series-mahabharata.html
```
Stages in order: `make_voice` -> `make_stills` -> `make_thumbnail` -> `make_video` -> `make_audio` -> `qa_episode`; each skips work whose outputs
exist. Load the Google key first for the voice: `set -a; . ./.env; set +a` (read from `GOOGLE_TTS_API_KEY`, never printed).

## What costs money, and the guards
- **Voice:** Google Cloud TTS Chirp 3 HD `hi-IN-Chirp3-HD-Enceladus`, about 500-700 characters per episode. Every line is cached by content hash
  (`data/cache/google-chirp3`), so a rerun is free; `--max-chars` refuses a run above the limit; the monthly cap is on `/settings`. Per-word
  pronunciation fixes go in `config/pronunciations.json` (changing one re-synthesises only the lines that contain the word).
- **Pictures:** Codex image tool, about 1 minute per picture, 7 per episode. A prompt already in the image library is reused (no call). A call can
  time out after 10 minutes; rerun `make_stills` (finished pictures are skipped). Every picture is catalogued with its prompt
  (`scripts/asset_catalog.py`, dashboard page Images).
- **Everything else is local and free:** Whisper small (word timing), FFmpeg, Pillow.

## Look and sound
- Art bible `config/mahabharata-art-style.json`: painterly Raja Ravi Varma / Amar Chitra Katha look, authentic Indian costume, no European or Greek
  architecture, no text in the picture. Characters have fixed descriptions (Shantanu, Ganga, Devavrata, Bhishma, Satyavati, Nishadraj); add a
  character there before using a new `{token}` in a prompt.
- Camera: `make_video` renders a 2.5D depth-parallax camera by default (`scripts/series/parallax.py`; Depth-Anything-V2-small, Apache-2.0, quantised ONNX,
  about 4 s per picture, cached in `work/depth/`). One-time model download (27 MB):
  `curl -L -o data/cache/depth/model_quantized.onnx https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model_quantized.onnx`.
  `--classic` selects the older flat crop-and-push camera, and it is used automatically (with a warning) if the model file is missing.
- Crops default to large windows so faces stay inside the frame; give `crops` per still when a picture needs a tighter shot.
- Audio: music bed and climax track per episode from the operator's Star Plus intake (an operator statement of permission, not a verified licence),
  closing theme "Yada Yada Hi Dharmasya" after the last word, whoosh/thud on scene cuts, risers and impacts from `cues`. Mastered to -15..-13 LUFS and
  true peak at or below -1.5 dBTP, measured on the encoded file; if AAC overshoots, `make_audio` trims and re-encodes.
- Thumbnails: gold Devanagari headline (Noto Serif Devanagari Bold through Pillow with RAQM), episode badge, series strap, 16:9 and 9:16.

## Review checklist (a person or an AI)
1. Open `qa/contact.png`: faces inside every frame, costume consistent, no stray text, captions legible.
2. Listen once: voice pacing and pronunciation, music not covering words, the closing theme after the last word.
3. `qa/report.json`: all gates PASS (resolution, frame rate, duration, audio, loudness, contact sheet, thumbnails, caption drift).
4. Read the script against the cited sections; check the `source` line.
5. Optional: `.agents/skills/om-video-quality/qa_check.py` expects a pipeline `content_package.json`, which series folders do not have, so one gate
   fails by design.

## Objective listening proxy
`python -m scripts.series.check_intelligibility data/series/mahabharata/ep01` transcribes the clean voice and the final mix with local Whisper and compares both
to the script (`qa/intelligibility.json`). On 6 Dec the clean voice scored only 0.43-0.60 (Whisper small's Hindi accuracy is the limit) and the final mix
lost 0-0.07 against it, so the music is not masking the words. It does not replace listening for pacing, tone or pronunciation.

## Hook review
`docs/series-hook-review.md` is a Codex editorial review (no audience data). Concrete suggestions that matched the cited Ganguli sections were adopted in the
6 Dec re-render (episode 1, 3, 4, 6 hooks and several closing lines); it could not check the source text itself.

## Bring the result into the dashboard
`scripts/import_videos.py` (see `docs/importing-videos.md`) lists a finished file in Generations from a small JSON manifest; the pictures are
already on the Images page. Approval, scheduling and upload stay manual and are not part of this pipeline.

## Known limits and troubleshooting
- The video step takes about 20 minutes per episode on this host (Whisper alignment plus FFmpeg). Run one heavy job at a time.
- The root disk is a spinning drive: a test run and a render at the same time saturate it (`/proc/pressure/io`), and SQLite lock errors and very slow
  commands appeared under that load. The database lock wait is now a setting (`database.busy_timeout_ms`, default 30 s).
- Caption timing uses the aligned words; if the Whisper model is missing it logs the fallback and splits by character count.
- An unknown `{token}` in a still prompt stops `make_stills`.
- Faces can drift between pictures for the same character; compare the contact sheet and redraw one still with a tighter prompt if needed.

## Replacing the music (licensed or original)

The six existing episodes still use intake tracks until the operator decides to swap them. The operator's reported permission is not a verified licence document. Register an already downloaded track only after reviewing its rights (see [music licence checklist](music-licence-checklist.md)):

```bash
python -m scripts.series.add_licensed_track track.wav --id my-track --title 'Title' --artist 'Artist' --source-url 'https://example.org/track' --licence 'CC-BY 4.0' --licence-url 'https://example.org/licence' --attribution 'Exact credit' --commercial-use yes --content-id-note 'none stated' --verified-by 'Reviewer' --verified-on 2026-12-06
python -m scripts.series.swap_music data/series/mahabharata/ep01 --bed my-track --climax my-track --end my-track
python -m scripts.series.swap_music data/series/mahabharata/ep01 --bed my-track --climax my-track --end my-track --out proposed-episode.json
```

Registration records the source and licence URLs, artist, title, exact attribution, commercial-use decision, Content ID note, reviewer and verification date, plus the audio checksum and duration. Allowed names are CC0, CC-BY 4.0, CC-BY 3.0, Pixabay Content Licence and YouTube Audio Library. Other reviewed licences, including original music, require `--licence-other-reviewed` and evidence; that flag records an operator override, not automatic legal verification. CC-BY requires attribution. Only commercial-use `yes` is accepted. `--list` and `--show ID` inspect the registry. The swap command plans by default; `--out` creates a new spec and never changes the existing one or media. Review the proposed spec before using it in an episode build.

At audio-build time licensed tracks generate `credits.txt` and `work/music.json`; QA reports the music details. The `music_licence` gate is PASS when every slot has valid registered evidence, NOTE for any remaining intake slot, and FAIL for missing or invalid licensed evidence. A NOTE does not fail the episode. This records review evidence, not a guarantee of rights. Recreating or imitating a copyrighted theme to avoid detection is not supported.

## Ambient motion (experimental)

`make_video EP_DIR --ambient` opts into subtle water, near-depth breathing and sway, warm-light flicker, and frame luminance variation on the depth-parallax camera. It is off by default and requires the depth model. The masks are colour and depth heuristics, not semantic water or figure detection; review each actual shot for misplaced motion and edge artifacts. Ambient clips use `work/shots-ambient/`, separate from the plain clips.

To compare a single numbered shot, with its existing `work/depth/<still>.npy` cache, use `python -m scripts.series.make_ambient_preview EP_DIR --shot 1 --seconds 3 --out PATH_PREFIX`. It writes separate `-plain.mp4` and `-ambient.mp4` files and refuses existing outputs. Inside series episode folders, previews are restricted to `work/experimental/`. This is experimental and has not been validated on real footage.

## Second music pass: six licensed tracks, audio only (7 Dec 2026)

Status: **IMPLEMENTED; nobody has listened to the new mixes yet.** Nothing is applied to the episodes: `epNN/` (voice, `work/final.wav`, `final.mp4`) is untouched.
Registered with `add_licensed_track` from each `candidate.json` (`data/music/licensed/`): Nu Flute, Big Drumming, The Curtain Rises, Discovery Hit (Kevin MacLeod, CC BY 4.0, credit required),
Indian Bansuri Flute Tarana Raga Music (boopul) and Epic Drums Stomp Percussion (MiroMaxMusic), both Pixabay Content Licence. No field of these six says NOT VERIFIED, but every licence field
comes from the operator-supplied review (the agent did not re-read the pages); the Pixabay ones also say "save the licence certificate before publishing", and the bansuri is labelled AI generated.

```sh
PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.make_audio_music2 data/series/mahabharata/ep01     # -> ep01_music2/{final_new.wav,final_new.mp3,music_plan.json,credits.txt}
-m scripts.series.check_intelligibility EP_DIR --audio EP_music2/final_new.mp3 --out EP_music2/intelligibility.json   # faster-whisper small only
-m scripts.series.build_music2_assets   # -> data/hosted/music2/ (45 s clips at -20 LUFS, CURRENT/NEW mp3, joined stories, manifest.json)
-m scripts.series.build_music2_pages data/hosted/music2/manifest.json --out-dir data/hosted   # music-six.html, story-audio-compare.html
```
- Plans (the story reasoning, per episode) live in `scripts/series/music2_plans.py` and are copied with measurements into each `music_plan.json`. `scripts/series/analyse_music.py` measures the tracks (tempo, energy over time, band balance; tempo is unreliable on the flute tracks).
- Music changes only on line starts, as a 1.0 s equal-power crossfade (0.7 s before the line, 0.3 s after). Discovery Hit is only ever its first 5 s (0.3-5.0 s) looped with a 1.2 s crossfade. Big Drumming is high-passed at 140 Hz (it is 80-95% below 250 Hz). Stomp hits and the Curtain Rises sting sit outside the ducked bed, 0.25 s before the cue line / at the end of the last word. Cliffhanger episodes (2, 4, 6) end on the Discovery Hit loop, not a sting.
- Same voice, ducking, SFX (`make_audio.add_effects`, factored out of `make_audio.main`), mastering and shared mix chain as the current mixes. The encoded mp3 is gated at -15..-13 LUFS and true peak at or below -1.5 dBTP (aimed at -14.5).
- `credits.txt` per episode holds the exact CC BY 4.0 blocks for the MacLeod tracks used; the Pixabay credit is optional and appears on `music-six.html`.
- Measured, not heard: new mp3 -14.5..-14.8 LUFS, -1.8..-2.3 dBTP. Whisper-small similarity of the new mix against the clean voice: drop 0.006, 0.094, -0.002, -0.011, -0.006, -0.015 (episodes 1-6); episode 2 is the one to listen to for the music masking words. It is a proxy for words only. Applying a version means re-muxing `final.mp4` per episode, which waits for the operator's choice.

### Episodes 7-9 (7 Dec 2026)
- New episodes (`config/series/mahabharata/ep07..09.json`, Ganguli Adi Parva CI-CIII): Chirp 3 HD voice, Codex stills (append "tall vertical 9:16 portrait composition" to a still prompt if it comes back the wrong shape; 941x1672 expected), parallax video, then `make_audio_music2 EP --mux EP/work/video.mp4` writes `epNN_music2/final_new.mp4`, which is copied to `epNN/final.mp4`. Ambient editing is no longer used.
- Technical QA PASS for all three (-14.2..-14.5 LUFS, TP <= -1.8; caption drift SKIPPED, no Whisper model supplied). Contact sheets inspected for 8 and 9. Nobody has listened to or watched the full videos. Imported to Generations as read-only entries via `docs/manual-imports-20261207-mahabharata-eps7-9.json`.
- Step-by-step runbook with the helper scripts: `series-new-episode-runbook.md`.

### Episode 10 (21 Dec 2026)
- Made after the repository folder moved to `~/docker/projects/tubeforge`, as an end-to-end check of the pipeline (voice, Codex stills, parallax video, `finish_episode`, import). `config/series/mahabharata/ep10.json` (Ganguli Adi Parva CIV-CV opening) answers episode 9's closing question: Parashurama, the Kshatriya widows, Dirghatamas and Vali, Bhishma's proposal. It ends on Satyavati's secret (the next part). A `parashurama` character was added to `config/mahabharata-art-style.json`.
- Billed: 803 voice characters (Google Chirp 3 HD), 7 Codex images (no timeouts, no redraws). Stills are 941x1672 and are catalogued in the image library under `mahabharata-ep10`; the dashboard Images page and Generations both show them (checked signed in, temporary admin removed afterwards).
- Technical QA PASS on all 9 gates, including caption drift (run afterwards with the local faster-whisper small snapshot; `finish_episode` itself has no `--model` option and skips that gate). Loudness -14.2 LUFS, -2.1 dBTP. The contact sheet was inspected. Nobody has listened to or watched the full video. Imported as a read-only entry via `docs/manual-imports-20261221-mahabharata-ep10.json`; nothing uploaded.
