# Long-form Hindi film, worked example: "रामायण सच में कब हुई थी?"

Status: **IMPLEMENTED** (rendered end to end; not listened to or watched by a person; not approved or published). Branch `feat/hindi-longform-ramayan`. Research and thesis: `docs/epics-history/hindi-ramayan/` (`research.md`, `video-learnings.md`; `script-hi.md` is the first draft, superseded by `config/longform/ramayan-kab-hui/script.txt`).

## What exists
| Piece | Where |
| --- | --- |
| Authored script (80 scenes, Hindi) | `config/longform/ramayan-kab-hui/script.txt` |
| Title, style, sources, 51 image prompts | `config/longform/ramayan-kab-hui/images.json` |
| Script + images to validated plan | `scripts/longform/build_plan.py` |
| Chirp 3 HD in the documentary pipeline | `media/voice.py` (`chirp_tts`, `chirp_uncached`), `scripts/docu_make.py` (`--tts google`, `voice-check`) |
| Tests | `tests/test_chirp_voice_adapter.py` |

It reuses the existing documentary pipeline (`src/tubeforge/docu/`, `docs/docu-video-plan.md`): Ken Burns shots over stills, one shared speech path, one shared mix and master. Nothing was copied into a new module.

## Recipe (repeat for the next story)
Run from a worktree with `data/`, `models/` and `.venv-benchmark` symlinked. Use `PYTHONPATH=src TMPDIR=$HOME/tmp`. Heavy steps run one at a time in the background.

1. **Research and thesis** into `docs/epics-history/<topic>/research.md`. Verify numbers against the primary text or paper and write a ledger of claims you could not verify. Never voice them as fact (see "Claims ledger" below).
2. **Study references.** `vidiq_youtube_search` for top videos, `vidiq_video_transcript` (5 credits each), then note structure in `video-learnings.md`. Copy structure, never wording.
3. **Author the script** in `script.txt`: `# chapter`, then for each scene an `@ image_id ...` line and one paragraph of 12 to 55 words. Open with the operator's question; no mention of the narrator being an AI (the platform label does that); end with the subscribe line. Add concrete stories, not just argument.
4. **Image prompts** in `images.json`: one style prompt (must say "no text"), about 50 image ids by kind. Reuse ids across scenes of a chapter.
5. **Build the plan:** `python scripts/longform/build_plan.py config/longform/<name> --out data/docu/<name>`. It lends a long scene the pictures of its neighbours so no shot passes 12 s, and reports characters to voice.
6. **Check the voice bill before any spend:** `python scripts/docu_make.py voice-check --plan data/docu/<name>/plan.json`. The monthly cap is the Setting `google_tts.monthly_char_cap` (default 20,000). Raising it is an operator decision; this film needed it raised to 60,000 (approved 7 Dec 2026).
7. **Images** (Codex image tool, rate limited): `python scripts/docu_make.py images --plan ... --out data/docu/<name> --provider codex-sheet --max-images 14 --workers 2`. Four pictures per call; 51 images took 13 calls and about 25 minutes. Look at a contact sheet of every image before rendering.
8. **Render with Chirp:** `python scripts/docu_make.py render --plan ... --out ... --provider folder --tts google --max-chars <voice-check number> --no-captions --min-seconds 600 --max-seconds 3600` (background). Google key: `GOOGLE_TTS_API_KEY` in the environment (read it from `.env`; do not `source` that file).
9. **QA:** `.agents/skills/om-video-quality/qa_check.py <run dir>`, then a contact sheet of the final and look at it.
10. **Import to Generations:** `scripts/import_videos.py` with a manifest (reference-only, unpublished). See `docs/series-new-episode-runbook.md` step 8.

## Optional documentary overlays and effects

- Set `"zoom": 0.07` at the top level for gentler camera movement. Omitted zoom uses 0.14.
- Add scene `overlays` with a `kind` of `place`, `calc`, `list`, or `stat` and one to eight lines of text. `at` is a fraction of measured scene narration and defaults to 0.12. `hold` sets the time after the final calculation or list line and defaults to 2.5 seconds. The renderer keeps cards within the narration window and staggers them when needed.
- Add scene `fx` as an ordered list of effect IDs. Pass `--fx-dir PATH` containing the clips and a `manifest.json`, for example `{"embers":{"file":"embers.mp4","mode":"screen","opacity":0.55,"credit":"Artist / licence"}}`. Supported modes are `screen`, `overlay`, and `normal`. The description credits each used effect.
- Overlays render with `--no-captions`. Use `--fonts-dir PATH` to supply local fonts for libass. The overlay font names are Yatra One, Teko, Rozha One, and Hind SemiBold.

## Gotchas hit
- Sourcing `.env` fails on one malformed line and echoes part of a value in the error. Read only the key you need.
- `sanskritdocuments.org` sometimes returns nothing; `valmikiramayan.net` works. The source list in `images.json` was link-checked on 7 Dec 2026: the original Vishnu Purana PDF link was dead (404) and Britannica returned 403 to scripts, so they were replaced by a working Wisdomlib page (Wilson translation, which also shows that 3,600 divine years for Treta includes 300 years of twilight each side) and Wikipedia.
- `codex-sheet` panels are 836x470 upscaled; they look soft only under zoom. For a hero shot redraw one image with `--provider codex`.
- `docu_make.py render` writes the English "AI voice and AI illustrations" disclosure into `description.txt`; keep it (platform disclosure) but it is not spoken.

## Claims ledger (what the script does not claim)
See `docs/epics-history/hindi-ramayan/research.md`. In short: the Setu is described as a real natural-looking limestone and coral structure of disputed age; carbon dating is described as dating living material, not the rock; floating stones are reported as observed with debated explanation; "Rama's footprints" claims, Dwarka and Ayodhya archaeology are left out. Folk and later-tradition episodes (squirrel, Shabari's tasting, Lakshman rekha, the ring plate, the Kevat) are flagged in the narration as not from Valmiki.

## What was measured, what was not
Measured (7 Dec 2026): 80 scenes, 3,344 words, 124 Chirp sentences, 16,009 characters billed (cap raised 20,000 to 60,000 by the operator beforehand). Narration 1,064 s, film 1,113 s (18.5 min), 1920x1080 25 fps h264/aac, 363 MB, mastered about -14.5 LUFS with true peak -2.0 dBTP (three measured correction passes). 51 images in 13 Codex sheet calls, about 25 minutes; render about 29 minutes. A contact sheet of the final was viewed: consistent style, no lettering in any frame. `qa_check.py` is a Shorts checker; its only FAIL is the missing `content_package.json`, which a documentary does not have.

Imported to Generations as job `56f97ad505384ea3b35067735f4c038a` (read-only, unpublished) with `docs/manual-imports-20261207-ramayan-kab-hui.json`.

Not measured: nobody has listened to the full narration or watched the film; Chirp pronunciation of Sanskrit names is unreviewed; the music is the pipeline's generated bed, not a chosen track.

## Next ideas for the channel (Hindustan and Hindu dharma stories)
Reuse this recipe: the Shabari/Jatayu/Hanuman stories as separate 8 to 10 minute films; "Mahabharat ke 18 din" using the Mahabharata art bible; the Ayodhya Deepotsav history; Kumbh Mela origins (Samudra Manthan); Char Dham and the Jyotirlinga stories; Chanakya and the Mauryan founding; Shivaji's forts. Each needs the same research ledger first.

The upload package includes `captions.srt` (303 Hindi cues) and `tags.txt`. SRT timing is character-proportional within the saved scene windows. The offline Whisper trial crossed the host memory-pressure limit before producing alignment.
