# scripts/series

Resumable per-episode pipeline for the Mahabharata Shorts series (works for any series folder). Full guide: `docs/series-production.md`.

    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.run_episode data/series/mahabharata/ep01 --plan   # what would run
    PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.run_episode data/series/mahabharata/ep01          # run the missing stages
    scripts/series/run_series.sh mahabharata 1 6                                                                   # unattended, one at a time

Stages (each is also a module you can run alone): `make_voice` -> `make_stills` -> `make_thumbnail` -> `make_video` -> `make_audio` -> `qa_episode`.
`episode_spec.py` validates `episode.json`. Nothing here publishes.
