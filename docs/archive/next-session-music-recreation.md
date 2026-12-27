# Prompt for the next session: re-create the Mahabharata story audio with the chosen music

Paste everything below the line into a new Claude Code session opened in `/home/uditaswal/docker/tubeforge/tubeforge-dev` (branch `dev`).

---

You are continuing work on TubeForge (read `CLAUDE.md`, `AGENTS.md`, `docs/HANDOFF.md`, then `docs/series-production.md` and `scripts/series/README.md`). Use Codex agents for the majority of coding (`codex exec -C <worktree> --sandbox workspace-write "<prompt>"`, one worktree per job under `../tubeforge-<topic>` on a `feat/<topic>` branch; Codex cannot write through the `data/` symlink, cannot use the network, and must not commit). Do the small glue yourself. Never publish, upload or spend on a paid API without asking. Never delete anything under `data/` (use `scripts/safe_clean.py` for scratch). Keep the operator informed only when something major happens.

## What exists
Six finished Mahabharata Shorts (episodes 1-6) in `data/series/mahabharata/epNN/` (spec `episode.json`, narration `work/voice.wav|npy|json`, final `final.mp4`, `work/final.wav`). Do NOT change or overwrite any of these; every new output goes into new folders (for example `data/series/mahabharata/epNN_music2/`). The narration is Google Chirp 3 HD Enceladus and is final.

Candidate music is already downloaded, with licence records, in `data/music/candidates/` (`<NN>-<slug>/candidate.json` and `manual/<slug>.json`). The operator chose these six to use, mostly:
1. Nu Flute (`02-nu-flute`), Kevin MacLeod, CC BY 4.0 (credit required)
2. Big Drumming (`05-big-drumming`), Kevin MacLeod, CC BY 4.0
3. The Curtain Rises (`08-the-curtain-rises`), Kevin MacLeod, CC BY 4.0
4. Discovery Hit (`09-discovery-hit`), Kevin MacLeod, CC BY 4.0: use ONLY its first 5 seconds, looped where a longer bed is needed
5. Indian Bansuri Flute Tarana Raga Music (`manual/boopul-bansuri-flute-tarana-raga`), boopul, Pixabay Content Licence (labelled AI generated on Pixabay; the operator is fine with AI-generated tracks)
6. Epic Drums Stomp Percussion (No Copyright) (`manual/miromaxmusic-epic-drums-stomp`), MiroMaxMusic, Pixabay Content Licence

The operator said "mostly these": a track from the other candidates may be used only when none of the six fits a moment, and you must say why. Do not use the Star Plus intake tracks in the new mixes.

Tools already in the repo: `scripts/series/` (`make_audio.py`, `run_episode.py`, `qa_episode.py`, `add_licensed_track.py`, `swap_music.py`, `build_music_compare.py`, `check_intelligibility.py`, `host_results.py`), `src/tubeforge/media/` (mix, mastering, dramatic cues), SFX in `src/tubeforge/assets/sfx/epic/`. The review server is `scripts/review_server.py` (threaded, HTTP Range support, 127.0.0.1:62070, root `data/hosted`; start it with `nohup python3 scripts/review_server.py --port 62070 --root data/hosted &` from the main checkout if it is not running). Give the operator links plus the tunnel command: `ssh -L 62070:127.0.0.1:62070 <server>`.

## The job
1. **Register** the six chosen tracks with `scripts/series/add_licensed_track.py` (licence evidence from each `candidate.json`; where a field says NOT VERIFIED keep it that way and warn). Do not register anything else.
2. **Choose the music by the story, with judgement, per episode.** Read each episode's `episode.json` (`lines`, `cues`, `source`) and listen-by-analysis (look at each track's tempo, energy over time, instrumentation with `scripts` or the audio-listening skill) to decide, line by line, which track sits under which part: for example a calm flute for the Ganga/Shantanu meeting, drums for a broken promise or a vow, a short hit at a turn, a closing sting after the last word. Write your reasoning for each choice in one or two lines per episode (a `music_plan.json` per new folder plus a short table in the chat). The choices must serve the narration: speech stays clear, no abrupt switches mid-sentence, transitions on line boundaries or on the existing cut times in `work/cuts.json`, loop Discovery Hit's first 5 s seamlessly (crossfade the loop point), final loudness -15..-13 LUFS and true peak at or below -1.5 dBTP measured on the encoded file.
3. **Build new audio only** (no video re-render yet): for each episode produce `epNN_music2/final_new.wav` and `final_new.mp3` mixed from the existing narration, the existing SFX design and the new music; also produce one continuous `full_story_new.mp3` that joins episodes 1-6 in order with a short gap. Keep the current audio for comparison.
4. **Side-by-side listening pages** (hosted on port 62070, new files only): 
   a. `music-six.html`: the six chosen tracks next to each other (45 s normalised clips at -20 LUFS, Discovery Hit shown as its 5 s loop), with licence, credit text and the role you assigned each;
   b. `story-audio-compare.html`: for each episode a CURRENT mix player and a NEW mix player next to each other, plus the one-paragraph music plan, and the full story players (current joined vs new).
   Make the page mobile-friendly and make sure the media is served with Range support.
5. **Credits**: write `credits.txt` per episode containing the exact CC BY 4.0 credit blocks for the Kevin MacLeod tracks used (Nu Flute, Big Drumming, The Curtain Rises, Discovery Hit) so the operator can paste them in descriptions.
6. **Quality gates**: run `qa_episode.py`-style loudness and intelligibility checks (`check_intelligibility.py` with the faster-whisper small model; the medium model thrashes this 3.7 GB host) on each new mix; report the numbers honestly. The disk is a spinning drive: run one heavy job at a time and check `/proc/pressure/io` first.
7. **Do not** swap the music into the existing episodes or re-render any video until the operator has listened and chosen. Then ask which version to apply.

## Also fix (small, delegate to Codex)
- `scripts/import_videos.py` records artifact paths as host-absolute (`/home/uditaswal/...`), which the dashboard container cannot open, so imported videos did not play (HTTP 410). The existing rows were already corrected to repo-relative `data/artifacts/...` on 7 Dec (database backup `data/tubeforge.db.bak-20261207-0301-before-path-fix`). Make the importer store repo-relative paths and add a test.
- Check the dashboard Generations page plays the six `महाभारत कथा भाग N` entries (sign in with a temporary admin created with `docker compose exec -T web tubeforge create-admin ... < /dev/null`, delete it and its sessions afterwards).

## Rules recap
New folders only; commit on feature branches, merge to `dev` when tests pass, never to `main`, never push; update `docs/series-production.md` and keep `docs/HANDOFF.md` at or below 60 lines; run only focused tests (the full suite takes hours on this host and has 60 failures that also fail on the baseline); report what you verified and what you did not (nobody has listened to the new mixes until the operator does).
