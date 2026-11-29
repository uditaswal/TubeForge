# Music library

A tagged, standard-named library with an instant "which track for this story?" lookup and a mix-into-clip tool.
Code: `src/tubeforge/music_library/`; CLI: `scripts/music_library.py`; tracked metadata: `config/music-library.json`.
The audio itself stays in `data/music/` (git-ignored on purpose, see below).

## Rights tiers (priority, lower first)
| Tier | Meaning | Example |
|---|---|---|
| 1 | free licence we can name | Pixabay Content License (PoorArtistt) |
| 2 | free download, terms not verified; a "royalty free" label on a video is not a licence | Yellow Tunes, AShamaluev ("credit the artist") |
| 3 | murky: broadcast music supplied by the operator, who reports permission from Star Plus | Mahabharat BGMs |

`suggest` ranks by mood, energy, instruments and length, then subtracts a tier penalty (0 / 6 / 40). So a tier-3 track is chosen when
it fits the mood clearly better than anything free, or when the story is about its character (a Krishna story gets Krishna's themes,
+100). `--no-murky` removes tier 3 entirely.

## File names
`<source>_<subject>_<mood>_<energy>_<bpm>bpm_<seconds>s_<id6>.mp3`, e.g.
`starplus_krishna-leela-humming-flute-version-01_playful_low_123bpm_0062s_e7654a.mp3`. `id6` is the start of the file's SHA-256, so a
name can always be checked against its content. `bpm` is 000 when there is no steady pulse (drones, pads); BPM is approximate and
folded into 60-150. The old names are in `data/music/rename-map.json`; the operator's catalogs (`catalog.json`, `intake-catalog.json`,
`additional-audio-catalog.json`) were updated and each kept a `.bak-rename` copy.

## What the tags are, honestly
Moods, characters and instruments come from the **file name and title** (plus the operator's own intake tags). Tempo, key and mode,
energy (relative to this library, with filename priors such as "war" = high, "sad" = low), brightness, arc and fades are **measured**
from the signal. Nobody listened to the tracks: treat tags as a first pass and correct `config/music-library.json` where an ear disagrees.

## Commands
```
scripts/music_library.py scan    --root data/music            # measure + tag every track -> data/music/library.json
scripts/music_library.py rename  --root data/music [--apply]  # standard names; never overwrites a file
scripts/music_library.py suggest --root data/music --story "..." [--mood calm] [--seconds 70] [--no-murky]
scripts/music_library.py add     --root data/music --clip in.mp4 --track <id> --out out.mp4
scripts/docu_make.py render ... --music <file> --music-credit "..."   # a reel/film: ducked bed + mastering + credit line
```
`add` lays the track under a clip that already has narration (levelled, faded, ducked, loudness-matched). A clip that already carries a
music bed should be rebuilt from its voice instead (`docu_make.py render --music`).

## Why the audio is not in git
It is 162 MB; the pre-commit hook blocks media; and the Star Plus rights are murky, which is a reason not to copy them to a remote.
The metadata with each file's SHA-256 is tracked, so the library can be verified and rebuilt from the files. If the free-licence
tier-1 tracks should be versioned later, add them with Git LFS in a separate change.
