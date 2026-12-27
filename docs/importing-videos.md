# Importing finished videos into Generations (manual insert)

Use this when a finished video exists as a file (a review render, a hand-made reel, an older output) but was not produced by a job, so it
does not appear in the dashboard's **Generations** list. One command tracks it there. No AI call, no tokens.

```bash
cd <repo root of the checkout whose dashboard you use>      # database paths are relative to it
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py docs/manual-imports-20261201.json --dry-run   # preview
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py docs/manual-imports-20261201.json             # import (backs up the DB first)
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py --remove <job_id> --yes                       # undo one entry
```

File-based publishing drafts automatically add their staged video to Generations. To backfill existing publications and completed production runs:

```bash
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py --backfill --runs-root build --dry-run
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py --backfill --runs-root build
```

Repeat `--runs-root` for each production output directory; only completed runs with `telemetry.json` are discovered. Missing finals are reported. The publication scan uses stored staged files; missing files are reported. Review dry-run output before importing. Backfill links matching telemetry when available and never approves or publishes a video.

The dashboard reads the database on every request, so entries show immediately; no restart. Run it with the worker idle.
Imported artifact paths are stored relative to the repository root so the dashboard container can open them.

## Manifest

```json
{"videos": [
  {"path": "artifacts/review/my-reel/final.mp4", "title": "My reel", "language": "hi",
   "description_file": "artifacts/review/my-reel/description.txt", "notes": "why it exists / which version"},
  {"path": "artifacts/review/rani-lakshmibai-20261128", "title": "Rani Lakshmibai"}
]}
```

Required: `path`, `title`. Optional: `language` (default `und`), `description` or `description_file`, `notes`, `audience`, `created_at` (ISO, default the
file's modification time), `script_file` / `timeline_file` (JSON objects, kept instead of the placeholders), `extra` (extra provenance).
Relative paths resolve against `--base` (default: the current directory). `path` is a single video file, or a complete reference bundle
folder (`final.mp4`, `cover.jpg`, `storyboard.jpg`, `script.json`, `timeline.json`, `SHA256SUMS`), which is imported as-is.

## What gets created

* A **read-only** job (`reference_only`, state `final_ready`) with the final video, a cover frame, a contact sheet and `script.json` / `timeline.json`.
  It can be watched but not retried, approved, deleted from the dashboard or published (the publisher refuses reference jobs).
* **Nothing is invented.** Unknown facts are marked: language `und`, audience "Manual insert (not available)", angle "Manual insert: details not
  available" (or your `notes`), and `script.json` / `timeline.json` carry `"manual_insert": true` plus a `not_available` list. Artifact provenance
  records `manual_insert` and the source path.
* `created_at` is the video's own date; `updated_at` is the import time. Search and Load more reach older entries.
* The verified video is copied into `data/artifacts/<job_id>/`.

## Safety

* Re-running is safe: a video whose bytes already exist as a `final` artifact is reported `already tracked` and skipped.
* `--dry-run` changes nothing. A real run first writes `data/tubeforge.db.bak-<timestamp>` (SQLite backup API, safe while the dashboard runs).
* `--remove` only deletes jobs that are `reference_only`, and only a folder directly under the artifact root.
* Only import finished videos, not test renders or audio demos. Importing is not approval or publication.

Code: `src/tubeforge/reference/manual_import.py` (built on `import_reference` in `import_bundle.py`); tests: `tests/test_manual_import.py`.
Record of the first batch (six finals, 1 Dec): `docs/manual-imports-20261201.json`.
