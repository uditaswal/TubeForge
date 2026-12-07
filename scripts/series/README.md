# scripts/series

Resumable per-episode pipeline for the Mahabharata Shorts series (works for any series folder). Full guide: `docs/series-production.md`.

    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.run_episode data/series/mahabharata/ep01 --plan   # what would run
    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.run_episode data/series/mahabharata/ep01          # run the missing stages
    scripts/series/run_series.sh mahabharata 1 6                                                                   # unattended, one at a time

Stages (each is also a module you can run alone): `make_voice` -> `make_stills` -> `make_thumbnail` -> `make_video` -> `make_audio` -> `qa_episode`.
`episode_spec.py` validates `episode.json`. Nothing here publishes.

Licensed music: register evidence with `python -m scripts.series.add_licensed_track`, inspect it with `--list` or `--show ID`, then preview a replacement with `python -m scripts.series.swap_music EP_DIR --bed ID --climax ID --end ID`. Add `--out PATH` to create a separate proposed episode spec. See `docs/series-production.md` for the full workflow and licence caveats.

Experimental ambient motion is opt-in: `python -m scripts.series.make_video EP_DIR --ambient` requires the depth camera. For a single-shot comparison using an existing depth cache, run `python -m scripts.series.make_ambient_preview EP_DIR --shot 1 --seconds 3 --out PATH_PREFIX`. This creates `PATH_PREFIX-plain.mp4` and `PATH_PREFIX-ambient.mp4`; within an episode, outputs must be under `work/experimental/`. Existing outputs are never intentionally replaced. See the series guide for limitations.

New-music episodes: `check_stills EP` (flags non-9:16 stills), `finish_episode EP` (mix + mux + promote + QA after `make_video`), `make_import_manifest SERIES N...` (Generations manifest). Steps: `docs/series-new-episode-runbook.md`.
