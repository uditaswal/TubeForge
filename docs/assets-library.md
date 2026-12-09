# Asset library (operator-supplied pack, 8 Dec 2026)

**Location:** `data/assets-library/library/` (git-ignored data, about 8.4 GB, 10,483 files). Indexes: `index.json` (one record per file) and `INDEX.md` (counts and minutes per folder). Indexed 8 Dec: 10,493 files (audio 6,843 = 1,715 min, fonts 1,933, images 1,259, video 298, other 160), 0 probe errors. The zip that arrived was 6.97 GB: Drive parts 003–007 never arrived.
**Source:** "Creator Ka Ghar ASSETS 20+ GB", sent by the operator with scp as `assets.zip`, 6.97 GB.
- The Google Drive export arrived with parts 001, 002, 008 and 009. Parts 003–007 were **not** in the zip: those archives are missing, not corrupt.
- The pack also included `new one-004.7z`.

## Security scan (VERIFIED, 8 Dec)
| Check | Result |
|---|---|
| Outer zip: structure (`scripts/assets/scan_zip.py`) | 6 entries, no path traversal, no symlinks, no encryption. The 5 nested archives went to `_quarantine/assets/`, and the originals are kept. |
| Inner 7z archives (`scan_7z.py`) | 10,734 entries, none encrypted, no traversal or symlinks. 31 nested font/dice zips quarantined. |
| ClamAV 1.5.5 on the outer archives | 0 infected (signatures from 8 Dec). |
| ClamAV on every extracted file | **0 infected** among 10,483 files (8.41 GiB). |
| Real type vs extension (`sniff_tree.py`) | 10,679 files checked. 186 moved to quarantine, all of them `.fon` Windows bitmap fonts (an executable container by design, and useless on Linux). Nothing disguised. |
| Skipped by request | All `meme` folders (100 files): "childish", per the operator. |

Re-run on a new pack:
```bash
scan_zip.py PACK.zip r.json
extract_assets.py PACK.zip r.json DEST --skip memes,meme
# for each .7z, from a venv with py7zr:
scan_7z.py A.7z r7.json
extract_7z.py A.7z r7.json DEST/library --skip memes,meme
sniff_tree.py DEST/library s.json
# then ClamAV:
docker run --rm -v DEST/library:/scan:ro -v tubeforge-clamav-db:/var/lib/clamav --entrypoint sh clamav/clamav:stable -c 'freshclam; clamscan -ri /scan'
index_assets.py DEST/library
```

## Rights: what may be used (monetisation depends on this)
The pack has no licence of its own. File names show where things came from. Treat everything as **operator-supplied, licence unverified**, and record it like that in a description.

| Folder | Verdict | Why |
|---|---|---|
| `new one/Music/` (376 tracks) | **Do not use** | Commercial songs (Coldplay, Coolio, Dr Dre, Audiomachine, the Matrix soundtrack) and YouTube rips with video IDs in their names. These cause Content ID claims and strikes, and claimed videos are not paid. A few are Pixabay-style (`epic-action-113888.mp3`); use one only after finding its Pixabay page. |
| `new motin bg/` (68 videos) | **Do not use** | Downloaded from Pinterest ("From KlickPin …"): other people's videos. This is reused-content risk. |
| `Assets/drive-download-…` ("vibe cutter"), `Assets/Character PNG/` | **Do not use** | Another creator's Instagram assets (`@usereelifyprime`). |
| `All sfx/`, `NEW SFX ALL/`, `new one/SoundFX/` (about 6,500 sounds) | **Use, modestly** | Sound effects are rarely in Content ID. Prefer the generic packs (Cinematic, Whoosh, Paper, Camera, Keyboard & Mouse, Button, Switch, Notifications, Riser). Skip `Fart` and `Anime SFX` (same reason as memes). Credit line: "Sound effects: operator-supplied library". |
| `Assets/PAPER TEAR VIDEOS/`, `Assets/Overlays/` (light leaks, dust), `Assets/ANIMATED ARRROWS/`, `Assets/Animated letters/` (with mattes) | **Use, modestly** | Generic editing elements, green screen or matte. Use them as layers, never as the main picture. |
| `new one/Fonts/` | **Use only OFL/Apache families** | Each family has its own licence. Mukta, Kadwa, Sura, Yatra One, Palanquin Dark, Sumana, Vesper Libre, Kurale, Noto Sans, Barlow, Open Sans and Crimson Pro are fine. Exclude "personal use" fonts (eroded, good-boy, many signature fonts) and Kruti Dev / Chanakya (a legacy non-Unicode Hindi encoding that breaks text shaping). |
| `Assets/Emojis`, `Shadow emojiS`, `glowing icons`, `White Icons`, `Money Assets`, `Green Screen Animations`, `3d Hands` | **Avoid by default** | Unknown origin, and the look of a template. Our own SVG icons, logos and Codex art are more distinctive. |

## How to use it to raise editing quality (and stay non-template)
YouTube does not pay for "reused" or "repetitious, mass-produced" content. Real recorded sound and a few hand-feel layers help, *provided each video varies them*. Record what each video used in `docs/style-ledger.md`.

1. **Real SFX instead of synthetic ones.** The long-form kit's 16 earshot sounds (tap, whoosh, tick…) are synthetic. Map cue names to curated library takes (for example `whoosh` → `NEW SFX ALL/Whoosh/*`, `tick` → `Button`/`Switch` clicks, `tear` → `Paper Sound Effects`, `rise` → `Edit Sprint …/Riser`, `thud` → `Cinematic/Hit Metal…`). Pick variants per video, so two videos never share the same click.
2. **Paper-tear transitions** (chroma key) between chapters in Kahani/Mahabharata. This is an alternative to plain cuts, but use it in one series at a time.
3. **Light-leak and dust overlays** at 10–20% over Mahabharata stills: they add a filmic warmth that synthetic stills lack. Keep them off tech videos.
4. **Animated letters (matte)** for one kinetic-type hook per Short. Rotate with our own Chromium type animations.
5. **Hindi OFL fonts** (Yatra One, Kadwa, Sura, Mukta) for Kahani/Mahabharata titles and thumbnails. Rotate families per arc so thumbnails don't look stamped from one template.
6. **Cinematic risers, hits and reverse-suction whooshes** for Mahabharata dramatic beats (`media/dramatic_cue.py`). At most one per scene, as the existing SFX rule says.

## Implementation plan (numbered tasks; NOT STARTED unless marked)
_10 Dec: T1-T6 are IMPLEMENTED (code and tests; the curated SFX picks are measured but nobody has heard them, so not VERIFIED). T3 and T4 were checked on real library clips (contact sheet inspected); none of T3-T5 is wired into a renderer by default, they are library functions to call from the next video's recipe._
- **T1** Curated SFX catalogue (IMPLEMENTED: `scripts/assets/build_curated_sfx.py` -> `data/assets-library/curated-sfx.json`, 16 families x 5-12 takes, peak/mean measured with ffmpeg `volumedetect`, rights-clean only; listening page: `python scripts/assets/listen_page.py`, then serve `data/assets-library/listen` on a port; picks are screened by earshot (`scripts/assets/screen_sfx_earshot.py`: rejects clipped, too loud or mislabelled takes into `sfx-rejected.json`), but no human has heard them; family `tear` has only 1 passing take and `fizz`/`tap` 5).
  - From `index.json`, pick about 150 takes across 15 cue families.
  - Measure each take: loudness, peak, onset and length (earshot `measure`, no models).
  - Trim its silence and write `data/assets-library/curated-sfx.json`.
  - Acceptance: every family has at least 5 takes, LUFS-normalised previews, and a listening page on a port.
- **T2** Long-form kit uses the catalogue (IMPLEMENTED: spec `"sfx_library": "curated"`, seeded by slug or `sfx_seed`, picks recorded in `audio-report.json`; enable it in the next new video's spec, no published video is re-rendered).
  - Set spec `"sfx_library": "curated"`. The mixer picks a seeded variant per video and writes it to the style ledger.
  - Acceptance: two dry renders use different takes, and the mix QA (clicks, masking) passes.
- **T3** Overlay layer (IMPLEMENTED: `media/layers.py::apply_overlay`, screen blend, opacity 0.05-0.35, looped; at 0.2 on dark frames Dust is barely visible and Light leaks give a faint teal glow, so raise it for a stronger look).
  - Acceptance: frames inspected, size and bitrate within QA.
- **T4** Paper-tear transition (IMPLEMENTED: `media/layers.py::paper_tear`; the PaperRip clips are black/white mattes, not green screen, so the matte becomes the alpha of clip B; `invert` reverses the direction; chroma key is not needed).
  - Acceptance: a contact sheet shows a clean key with no green fringe.
- **T5** Font registry (IMPLEMENTED: `assets/fonts.py`, 8 OFL families incl. 7 Devanagari, picked per arc, files stay in the library and are not copied; the pack has no licence files, so OFL status comes from the Google Fonts family names). Original plan: the OFL fonts above copied to `assets/fonts/` with their licences. The thumbnail and title code picks a family per arc.
- **T6** Rights gate (IMPLEMENTED: `src/tubeforge/assets/rights.py`, `tests/test_assets_rights.py`; enforced on the curated-SFX path and the catalogue builder; other renderers do not read the pack yet).

## Not done
No asset from this pack has been used in a video yet. Earshot screening of SFX takes is done; the operator's listening confirmation is still pending.


## Own copy of the curated SFX (10 Dec 2026)
The operator approved using the curated sound effects and asked for them to be copied into TubeForge's own asset path. `python scripts/assets/install_curated_sfx.py` copies the 161 picked takes to `data/assets/sfx/library/` (21 MB, git-ignored like all of `data/`) and sets `"library"` in `curated-sfx.json` to that folder, so videos no longer read the imported pack. Re-run after `build_curated_sfx.py`. Long-form specs opt in with `"sfx_library": "curated"` (set for Laravel and observability; use it in every new spec). The licence documents are not held: this is the operator's approval, recorded here.
