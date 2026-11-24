# Clip bulk export handoff

Branch `feat/clip-bulk-export`, started from `fix/ui-polish` (`a3a6b04`), not merged or pushed. Status: **IMPLEMENTED** and checked in a signed-in browser at 390, 768 and 1440 px. No full suite was run.

## What it does

On the Clips page every finished clip has a **Select** checkbox, and the Clip jobs panel has **Download selected (N)** and **Clear selection**. The ZIP holds exactly the selected MP4s.

**Contract** (`api/clip_exports.py`, new; both routes need a Studio sign-in, and the POST needs the CSRF header like every other mutating route):

| Route | Behaviour |
|---|---|
| `POST /api/clip-exports` `{items:[{job_id, artifact, checksum_sha256}]}` | The browser never sends a path. Each reference is resolved on the server: the job must be a source-clip job, the artifact must be one of its manifest clips, the registry and manifest checksums must equal the expected one, and the file must be a real (non-symlink) `.mp4` inside the artifact folder. The ZIP is built on disk in a `.part` file, **hashing each file while it is written**; any difference from the selected checksum aborts the build and nothing is offered. Repeated selections are collapsed (`duplicates_ignored`); the same clip with two different checksums is a 422. Returns the file list (name, bytes, sha256) and a one-time `download_url`. |
| `GET /api/clip-exports/{id}/download` | Owner only (another user gets 404, a missing or expired ZIP 410). The file is deleted after the response is sent. |

**Names:** `NN-title-jobid8.mp4` (NN is the clip's number in its job; the title is the clip's hook title as ASCII words), with `-2`, `-3` added to a repeated name. Three clips titled "Why most side projects never ship", "...ship!" and "...ship (part two)" give three distinct names.

**Refusals** (each with a message that says what to do): 401 not signed in; 403 not a clip of a source-clip job, or a file outside the artifact folder; 404 job gone; 409 changed after selection, or changed while the ZIP was made; 410 file missing; 413 too large; 422 too many clips or a malformed reference; 429 another ZIP is being prepared; 507 not enough free disk.

**Scratch and cleanup:** ZIPs are built in `clip-exports/` inside `TMPDIR` (the data-disk scratch folder; override with `TUBEFORGE_CLIP_EXPORT_ROOT`). A ZIP is deleted after it is downloaded, a failed build leaves nothing behind, and every new export first deletes files older than the keep time.

**Settings** (group "Clip exports", read at the point of use): `clip_exports.max_clips` (20), `.max_mb` (1000), `.max_concurrent` (1), `.keep_minutes` (30), `.min_free_gb` (2).

**Browser behaviour** (`api/clip_export_ui.py`, new): selections are held in a map keyed by job, clip and checksum, so the page's 5-second refresh does not lose them. After a refresh, a selected clip whose file changed (new checksum) or whose job disappeared is unselected and the operator is told. The status line is truthful: "Preparing a ZIP…", then "ZIP prepared: 2 clips, 4.2 MB… your browser is downloading it; if nothing arrives, select the clips and try again" (the browser's own download cannot be observed), or the server's error in red.

## Shared files edited (small insertions, please reserve)

| File | Edit |
|---|---|
| `api/clips_ui.py` | **Two lines.** In `clipCard`, after `card.append(actions);` add `if(window.clipExportDecorate)window.clipExportDecorate(card,job,clip);`. In `render_clips_html`, import `CLIP_EXPORT_SCRIPT` and append it before `"</html>"`. |
| `api/app.py` | Two lines after `register_clips_routes(...)`: import and call `register_clip_export_routes(app, runtime, application_settings)`. |
| `core/runtime_settings.py`, `api/runtime_settings.py`, `docs/settings.md` | Five definitions, one environment row (`TUBEFORGE_CLIP_EXPORT_ROOT`), five doc rows. |

If the clip-review work changes `clipCard`, keep that one line after the card's actions are attached, and keep `clip.name` and `clip.checksum_sha256` in the clip payload (the export uses both).

## Commits

| Commit | What |
|---|---|
| `0efb77b` | The export module, browser module, settings, tests and the shared insertions. |
| second commit on the branch | Toolbar spacing fix and this document. |

## Validation

`tests/test_clip_exports.py` (7 tests, 23 s, all pass): names are readable, safe and collision-free; the sweep removes only old files; **selecting two of three similarly titled clips returns exactly those two files, byte-identical (sha256 matches the registry), the third absent, a repeated selection ignored, the file removed after download and a second fetch refused**; anonymous and missing-CSRF requests refused, another user cannot fetch a ZIP; a stale checksum, bytes changed while the ZIP is written, a missing file, a clip that is not in the manifest, an unknown job, a Short job, a path outside the artifact folder, a bad artifact name and an empty list are each refused, and none leaves a file in the scratch folder; the clip, size and concurrency limits and the expiry sweep; the Clips page carries the controls and the five settings are listed.

**Browser run** (throwaway app, three similarly titled clips of about 2 MB, script and log in `artifacts/review/clip-export-20261124/`, git-ignored): at 1440, 768 and 390 px the page showed three checkboxes; two were selected; a forced reload of the job list and a wait past the page's own 5-second timer left both selected with the toolbar still saying "2 clips selected"; the downloaded ZIP held exactly the two selected files and their hashes matched the originals (the third was absent); no console errors and no sideways scroll. At 390 px, after one clip's file was changed on disk the next download was refused with "…changed while the ZIP was being made. Reload the Clips page and select it again."; after the manifest recorded a new version of that clip the next refresh unselected it and said so. The scratch folder was empty at the end. Screenshots `sel-*.png`, `done-*.png`, `changed-file.png` and `unselected.png` were opened and checked; the first pass showed the toolbar buttons touching at 1440 px and the count wrapping at 390 px, which the spacing fix corrected (re-checked at 390 px).

## Not done / integration notes

- Revision outputs: the export finds a clip through the job's `clip_manifest`. A revision stored under another artifact name is not exportable until it is listed there (or `resolve` in `clip_exports.py` is extended); that belongs with the revision work.
- A clip made from an upload (feat/peakcut-uploads) is exported the same way, since it is a normal clip job.
- Download success cannot be confirmed from the page, so the message says the browser is downloading it.
- The real stack was not touched: no restart, migration, paid call, publish or merge. No new migration is needed.
