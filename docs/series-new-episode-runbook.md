# Runbook: add a new series episode and publish it to Generations

Worked example: Mahabharata episodes 7-9 (7 Dec 2026). Run from the `tubeforge-dev` checkout (or a worktree with `data` symlinked to the shared `data/`).
Prefix commands with `PYTHONPATH=src TMPDIR=$HOME/tmp` and use `.venv-benchmark/bin/python`. Nothing here publishes. Background: `docs/series-production.md`.

## Rules that bit us
- **One heavy job at a time** (stills, video render, mux). Check `/proc/pressure/io` and `pgrep -af 'make_video|ffmpeg|pytest'` first. The parallax render is IO-bound and takes 20+ minutes.
- Never delete under `data/`: rename (`.old-<reason>`). Codex agents cannot write through the `data/` symlink and have no network; the voice call needs `GOOGLE_TTS_API_KEY` (`set -a; . ../tubeforge-dev/.env; set +a`; never print it).
- Waiting: `tail --pid=PID -f /dev/null` or a Monitor until-loop. Commands over 10 minutes go to the background. Long chained `sleep` is blocked.
- Run the importer from the `tubeforge-dev` cwd: its DB and artifact root are cwd-relative, manifest paths must be repo-relative.

## Steps
1. **Plan the story.** Pick the next unused source sections (Ganguli translation, Project Gutenberg 15474; never repeat a covered story). Write ~120-160 Hindi words in romanised lines with the exact fields of `config/series/mahabharata/ep0N.json` (copy ep06): title, source, thumbnail, `lines`, auto-wrapped `captions`, seven `stills` (`s1..s7`, each covering lines), music (`bed nu-flute`, `climax big-drumming`, `end_theme the-curtain-rises`), cues, voice, words. New characters go in `config/mahabharata-art-style.json` so their look stays fixed.
2. **Music plan.** Add `PLANS[N]` to `scripts/series/music2_plans.py` (anchors `0`, `Ln`, `VE`, `D` with offsets; one story reason per change). Episode 7 ended with a Curtain Rises sting, 8 and 9 on a Discovery Hit loop. `tests/test_series_music2.py` is parametrized over PLANS: run it (fast).
3. **Voice** (billed per character, cached by content hash): `python -m scripts.series.make_voice data/series/mahabharata/ep0N`.
4. **Stills** (Codex image tool, billed): `python -m scripts.series.make_stills EP --yes --max-images 7`. A draw can hit the 10-minute timeout: re-run to finish. Then `python -m scripts.series.check_stills EP`; a wrong-shaped still is fixed as the docstring there says. **Look at the stills.**
5. **Thumbnail then video:** `make_thumbnail EP`, then `make_video EP` (background, one at a time).
6. **Finish:** `python -m scripts.series.finish_episode EP` does the new-music mix and mux (`make_audio_music2 --mux`), promotes `ep0N_music2/final_new.mp4` to `ep0N/final.mp4` and `final_new.wav` to `work/final.wav` (old files renamed), and runs `qa_episode`. Gates: -15..-13 LUFS, TP <= -1.5 dBTP on the encoded file. Without `--model` the caption-drift gate is SKIPPED; say so.
7. **View `ep0N/qa/contact.png`.** Gates never replace looking at frames.
8. **Import to Generations:** `python -m scripts.series.make_import_manifest data/series/mahabharata 7 8 9 --out docs/manual-imports-YYYYMMDD-NAME.json`, then from the tubeforge-dev cwd `scripts/import_videos.py MANIFEST --dry-run`, then for real. Entries are read-only and unpublished. Optional signed-in check: temporary admin via `docker compose exec -T web tubeforge create-admin ... < /dev/null`, then delete its `admin_users` and `auth_sessions` rows. Dashboard: `127.0.0.1:62065`.
9. **Docs and commit:** add the episodes to `docs/series-production.md`, edit the HANDOFF line in place (keep <= 60 lines), run the focused tests (`tests/test_series_music2.py`, `tests/test_series_music2_pages.py`, `tests/test_series_episode_tools.py`), commit on a `feat/...` branch or dev, merge to dev. No push, no main.
10. **Clean up:** `pgrep -af 'chrom|ffmpeg|make_'`, remove scratch under `$HOME/tmp`, unlink a worktree's `data` symlink before `git worktree remove`.

## Report honestly
State what was measured vs. heard (nobody listened unless the operator says so), the skipped caption-drift gate, billed voice characters, image timeouts and redraws.
