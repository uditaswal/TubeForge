# Data protection: what lives in data/

`data/` is git-ignored and holds the runtime state of TubeForge. In a git
worktree it is a symlink (`tubeforge-dev/data` points at
`../Youtube_Video_Producer/data`), so a path under `data/` can reach the real
folder through a link. Deleting through the link deletes the real files.

## What is irreplaceable or costly to regenerate

Never delete these to free space or to tidy a test run.

| Path (under `data/`) | What it holds | Why it matters |
| --- | --- | --- |
| `tubeforge.db`, `tubeforge.db-wal`, `tubeforge.db-shm`, `tubeforge.db.bak-*` | Jobs, approvals, script attempts, publishing state | The job history and the approval record. Schema or data loss here is not recoverable from code. |
| `backups/` | Database snapshots taken before migrations and risky changes | The only rollback point for those changes. |
| `cache/` (`gemini-tts`, `google-chirp3`, `kokoro`, `tts`, `pixabay`, `assets`, `clips-source`, `yt-dlp`) | Cached voice lines, stock assets and downloaded sources | Voice and asset calls are paid or rate-limited. A content-hash cache means a deleted line must be paid for again. |
| `art/` (`cast-library`, `catalog.json`, rendered stills) | Stored character and scene art | Image generation is paid. Reuse stored art; never regenerate a character (see AGENTS.md). |
| `proofs/` | Accepted proof renders and their stills, including `shantanu_v2` and `shantanu_v4` | Review evidence. Scripts in `scripts/viral_proof/` read these folders. |
| `music/` (`operator-supplied`, `mahabharata-intake`, `library.json`, catalogs) | Operator-supplied audio, its rights notes and the catalogs | Supplied material with permission records that cannot be re-downloaded. |
| `reference-reels/` | Downloaded reference reels, their info files and extracted audio | Research material. Kept local and unpublished. |
| `hosted/` | Symlinks served on loopback for the operator to view results | Deleting links breaks the review URLs the operator is using. |
| `live/`, `clip-uploads/`, `publishing/` | Recorded live footage, uploaded clip sources, staged publishing files | Source media that cannot be recreated. |
| `run/` | Runner sockets and the TLS front certificate | Deleting them stops the Claude and Codex runners until they are restarted. |

Everything else under `data/` (`artifacts/`, `docu/`, `benchmark/`, `logs/`,
`candidate_reviews/`, `codex-review/`, `fixture_candidates/`,
`illustrated-stills/`, `fake-artifacts/`, `config/`) is outside the scratch
allowlist and is protected by default. Some of it can be regenerated, but
generation may cost money, so decide that deliberately rather than by sweeping.

## The rule

**Never `rm` under `data/` except through `scripts/safe_clean.py`.**

`scripts/safe_clean.py` is dry-run by default, deletes only inside the scratch
roots (`$HOME/tmp`, `data/tmp`, `data/scratch`), and refuses any path whose real
location is a protected root, a database file, or reached through a symlink. It
checks every path before deleting anything, so one refused path blocks the whole
call. Use it like this:

```sh
python3 scripts/safe_clean.py ~/tmp/old-render            # lists, deletes nothing
python3 scripts/safe_clean.py ~/tmp/old-render --yes      # deletes
```

Its tests are in `tests/test_safe_clean.py`. Do not widen its allowlist to make
a cleanup work; move the scratch files into `$HOME/tmp` or `data/tmp` instead.

## Checking before you delete anything else

- `git check-ignore -v <path>` shows whether a path is ignored, but says nothing
  about whether it is safe to delete.
- Resolve symlinks first: `realpath <path>`. A link inside a scratch folder can
  point at a protected folder.
- When in doubt, ask the operator. Do not reset attempt allowances or re-run
  paid steps to recreate data that was removed.
