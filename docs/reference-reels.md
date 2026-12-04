# Reference reels (local study material)

Status: **IMPLEMENTED** (tooling only). Heavy steps (audio extraction, contact sheets, source separation, speech recognition) are written but **not run**; they wait for the operator-gated final phase in `doc-internal/plans/viral-reels-plan.md`.

## Storage rule
- The seven downloaded reels live only in `data/reference-reels/` of the main checkout: `<id>.mp4` plus `<id>.info.json`. `data/` is git-ignored, and the folder is mode 700.
- Never commit, copy, upload or publish the videos, the extracted audio, the frames or separated stems. The pre-commit hook also blocks `.mp4`/`.wav` and `data/` paths.
- Derived files (`manifest.json`, `<id>/…`) stay in the same git-ignored folder.
- Serving a folder over HTTP is allowed only when the operator asks for it. Bind to loopback and stop the server afterwards:
  `python -m http.server 8765 --bind 127.0.0.1 --directory data/reference-reels` (view through an SSH tunnel; see `docs/`).
- The source URLs and creator names are kept only for attribution in local analysis. Do not send them to any service.

## Tools (`scripts/reference_reels/`)
| Script | What it does | Runs now? |
|---|---|---|
| `manifest.py --dir DIR` | Reads `*.info.json` and hashes each video (read-only). Writes `DIR/manifest.json` with id, creator, duration, size, SHA-256 and source URL. Duration comes from the info file or ffprobe. | Yes (metadata only) |
| `extract_audio.py --dir DIR [--id ID] [--run]` | ffmpeg → `DIR/<id>/audio_16k_mono.wav` and `audio_44k_stereo.wav`. Dry run by default. | No (dry run only) |
| `frame_tile.py --dir DIR [--id ID] [--hook] [--run]` | ffmpeg `tile=6x2` contact sheet of 12 frames across the reel, optional 3-second hook sheet. Dry run by default. | No |
| `separate_bgm.py --wav WAV --backend demucs\|spleeter --i-know-this-is-heavy [--run]` | Wraps demucs/spleeter to split vocals from music. Refuses unless the flag is passed and `MemAvailable` is at least 1 GiB. | No |
| `analyze_template.md` | Per-reel analysis form: hook, lines, Hinglish register, pacing (wps), BGM, SFX/dramatic cues, captions, ending/CTA. | Fill by hand |

Run them with `.venv-benchmark/bin/python` (or system python 3 for the manifest). From a worktree, always pass `--dir` pointing at the main checkout's `data/reference-reels`.

## Light tests
`tests/test_reference_reels.py` uses temporary fake files and injected probes. It never reads real media and never calls ffmpeg.

## Constraints
- One heavy process at a time on the 3.7 GiB host. Check `pgrep -af 'ffmpeg|demucs|spleeter'` first.
- Use `TMPDIR=$HOME/tmp` (see `scripts/with_disk_tmp.sh`) for any heavy run.
