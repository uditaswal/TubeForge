# YouTube Studio quizzes for the next tech long-form (research notes, 9 Dec 2026)

Status: **NOT STARTED** (research only; no video made, nothing uploaded). Operator request 9 Dec: the next ProtoTech tech video
ships with quizzes in YouTube's own Quizzes feature, alongside the video.

![Studio editor, Quizzes tab, on the Observability video](images/youtube-studio-quizzes-editor.png)

## What is verified (from the operator's screenshot of Studio, 9 Dec)
- Quizzes are a tab of the Studio video editor, shown beside the player on a **29:15 long-form 16:9** video.
- **Add quiz** creates a quiz with: a **timestamp** (hh:mm:ss, defaults to 00:00:00), a **question** ("Quiz your audience..."),
  **answers** (two start; **Add an answer** adds more; each has a delete button), a **green tick** marking the correct answer
  (Answer 1 ticked by default; one tick shown), and an optional **explanation**.
- The timeline has a quiz row with a marker at the timestamp; Undo/Redo, **Discard changes** and **Save** apply to the whole tab.
- So a quiz is entered **by hand in Studio, after the video exists**. TubeForge cannot produce a file YouTube imports.

## What is NOT verified (do not assume)
- No official Help Center page about quizzes was found: searched Help topics "Edit your videos", "Manage your videos",
  "Optimize your videos" and the Help search (9 Dec); web search found only third-party posts.
  The 2022 Community-post quiz test (answers up to 80 characters) is a different format and not evidence for this one.
- Unknown: maximum quizzes per video, character limits (question, answer, explanation), maximum answers, whether several answers
  may be correct, eligibility (channel age/size, language, monetisation), whether Shorts or live are excluded, analytics.
- Unknown: any API or bulk import. The YouTube Data API v3 reference was not found to list quizzes; treat as **manual only**.
- To close the gaps: the operator types one long question and 6+ answers in Studio and notes where it refuses, and opens the
  **?** next to the feedback icon in the Quizzes tab for the help link. Record the numbers below, then delete this paragraph.

## Working limits until verified (conservative; fits any plausible cap)
2-4 answers, exactly 1 correct, question <= 100 characters, answer <= 60, explanation <= 150, 4-6 quizzes per video,
each quiz after the point where the answer was given in the video (+3-5 s), never in the first 30 s, none in the last 30 s,
plain text (no emoji, no links). Every question answerable from the video; the explanation names the source line from `research.md`.

## Plan (numbered so Codex or Claude can run "do T2")
_10 Dec search: no import path or file format for YouTube quizzes exists in YouTube's help pages or anywhere else I could find (they are entered by hand in Studio; see the first section for where), so there is nothing to upload. `quizzes.csv` is a spreadsheet to read and copy from. T2, T3 and T4 IMPLEMENTED (`pipeline/quizzes.py`, `quiz.json` per video, `make.py --stages quizzes`, `quizzes` file kind; drafts for Laravel (5) and observability (6) are in Generations, tests pass). T1 and T5 need the operator in Studio: the limits above are still guesses and no quiz has been entered._
| # | Task | Acceptance |
|---|---|---|
| T1 | Operator checks limits/eligibility in Studio (above) and sends the numbers | Limits table here replaces the guesses; status of this doc -> VERIFIED for rules |
| T2 | `quizzes` block in `spec.json` (or `quiz.json`): `{"at":"<spoken word>","q","a":[...],"correct":0,"why","src"}`; resolve `at` to seconds from `timeline.json` like cues | Unit test: timestamps land after the spoken answer; limits enforced; every `src` exists in `research.md` |
| T3 | Stage `quizzes` in `scripts/longform_tech/make.py`: writes `quizzes.md` (hh:mm:ss, question, answers, correct marked, explanation, copy-ready) | Real run on the Laravel/Observability timeline; read the output |
| T4 | Attach `quizzes` as a text artifact so **Description & files** shows it with a Copy button | Signed-in screenshots at 1440/390 px |
| T5 | Operator enters them in Studio (about 5 minutes) and saves; we record the real limits and any refusals | Screenshot of the saved timeline row |

## Next video: research checklist (before any paid call)
1. `docs/style-ledger.md` last rows and the last 2-3 videos' frames; pick a look that differs (monetisation: no templated repeats).
2. Topic chosen **by the operator**; then `config/longform-tech/<slug>/research.md`: every number and quote with a URL and date, nothing invented.
3. Script with a quiz-friendly structure: 4-6 self-contained facts, each stated clearly once so a question has one right answer.
4. Draft the quizzes from those facts with sources (T2), dry run, then the usual recipe in `docs/longform-tech.md`.
5. No Chirp or Codex-art spend without the operator's go-ahead (Google cap is 5,000,000 characters a month).
