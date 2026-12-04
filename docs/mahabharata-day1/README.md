# Mahabharata Day 1 (episodes 01-03): scripts, scores, videos

## v2 (4 Dec, same day): what v1 got wrong and what stops it recurring
v1 stays in Generations for comparison (`mahabharata-ep0N`); the corrected versions are `mahabharata-ep0N-v2`. Both unapproved.
| v1 fault (found by audit of the frames and text) | Fix in v2 | Guard that now refuses it (`rendering/cutout/qa.py`, also run before a job is queued) |
|---|---|---|
| Narration spoke of a newborn/child and never showed one (ep 02 sc 1, 3, 7; ep 03 sc 1, 3, 6, 7) | New Codex sheet: swaddled baby, Ganga holding the baby (stand, kneel at water, walking away); scenes cast them | `child-not-shown` (error) |
| Pratipa named in ep 01 sc 4, Vasu named in ep 02 sc 7, neither drawn | Pratipa sheet cells; Vasu in sc 7 | `named-not-shown` / `named-without-art` via the library `names` map (error) |
| Last scenes held one picture for 12-17 s (38-50 words) | Final scene split into answer and call-to-action (8 scenes), shorter lines | `long-static-scene` (warn above 26 words, error above 34 without a beat) |
| Green key fringe around the Vasu's halo | `halo` option in the library build clears it | build step, not a hand fix |
Still true in v2: figures only hold poses and breathe; ep 02's last scene is about 11 s of speech on one picture (warning, not error); reel pace is under 3.0 words/s; I have not listened to the audio.

## Producing the next episode without importing by hand
`scripts/kahani_submit_plan.py` queues a ready plan as a normal worker job; see "From the worker" in `docs/cutout-renderer.md`. It needs this branch merged into dev and the web/worker restarted: until then the live worker only knows the old look, so v2 was imported with the manual importer.


Series plan: `docs/mahabharata-shorts-series-plan.md` (dashboard-overhaul checkout). Status: **IMPLEMENTED** — three Shorts rendered, in Day review **unapproved**; no upload, no scheduling, publish times are placeholders.

| Ep | Video | Length | Words | Loudness | QA |
|---|---|---|---|---|---|
| 01 शंतनु ने गंगा को कौन-सा वचन दिया था? | job `batch-0a3397fd…` | 53.6 s | 153 | -14.6 LUFS / -2.1 dBTP | 0 FAIL |
| 02 गंगा अपने हर नवजात बेटे को नदी में क्यों ले जाती थीं? | job `batch-e51b8f0b…` | 58.9 s | 174 | -14.6 / -2.5 | 0 FAIL |
| 03 आठवें बच्चे को नदी में जाने से किसने रोका? | job `batch-81c1934e…` | 50.0 s | 142 | -14.7 / -2.2 | 0 FAIL |

- **Scripts** are original Hindi retellings written in the session (Claude), validated by `kahani.validate_output` and scored by `virality.score_plan` (all 100/100, advisory). Hook options per episode were scored too, but the scorer cannot separate them (several tie at 100), so the hook was chosen on accuracy to the source, not on score. Reproduce: `build_plans.py`.
- **Source**: K. M. Ganguli translation (public domain), Adi Parva Sambhava Parva sections XCVII-C, ibiblio SriPedia mirror. The BORI critical edition was not consulted (site blocked automated access; not circumvented). Ep 01 hook says "दिया" (Ganga set the condition and Santanu promised) rather than the plan's working "लिया", to match the text. Dialogue is retold, not verbatim. The Vasu who is saved is Dyu (Prabhasa); the Bhishma name is not used here (Ep 06).
- **Art**: five Codex image calls (2 character sheets, 2 background sheets, 1 poster sheet) → cast library via `scripts/build_cast_library.py --spec cast-spec.json`; the library spec's `halo` option clears the green key fringe in glows. Thumbnails: Codex poster panels + title, `make_thumbnails.py`.
- **Codex usage (observed)**: 5 sheet calls, 436 s total, 454,392 input tokens (about 330k cached), about 2,200 output tokens. Claude script/plan time and tokens: not measured.
- **Limits, honestly**: figures hold poses and breathe, there is no acting; reel pace is 2.84-2.96 words/s (QA warns, reel expects 3.0); music sits within 12 dB of speech in many stretches (QA warn); stress and voice (hm_omega) were measured, not listened to; Google voice not used. Ep 01 and 03 show Shantanu and Ganga on one stage for a long time with little change.
