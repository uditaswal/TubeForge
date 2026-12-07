# What the reference videos taught this script

Status: **IMPLEMENTED** as notes. Evidence is transcripts and metadata (public numbers observed 7 Dec 2026), not retention analytics; view counts show reach, not watch time. Scores from `hookscore.py` are English-trained: run on the Hindi hooks it returned WEAK for most (specificity 0, brevity 0), so the Hindi hook was chosen by judgment, not by score.

## Studied

| Video | Views | Length | What it showed |
| --- | ---: | ---: | --- |
| Real Thugesh, "Inside Mysterious REAL Ramayan Places in Lanka" (`baGaOs1qX5w`) | 12.9 M | 23:22 | Transcript read in full. |
| Dhruv Rathee, "The Truth about Ramayan" (`nZGq7NdL48Y`) | 16.3 M | 21:59 | Transcript read in full. |
| Crash Course Indus Valley; Historically "The Gulf Wars" | see [../research.md](../research.md) | | Studied earlier, not re-watched. English reference. |

The brief asked for top English history videos. I used the two English studies already in the repo and only added the two top-performing Hindi Ramayana videos from this session's search (five credits each). A fresh English-transcript study was not run.

## Patterns worth copying

1. **Start on a concrete image or place, not a topic.** Thugesh's first words are a physical thing on screen. Our hook starts with Hanuman and the ring plate.
2. **Promise the structure in the first minute** (Rathee: "three things"). Ours does the same at 0:50.
3. **Cite the exact chapter and verse when making a text claim**, which makes the claim checkable. We name Yuddha Kanda 22.
4. **Name the audience's objection before they do** ("ek sawaal aapke mann mein aaya hoga"). The Setu chapter answers four questions in order.
5. **Move through a journey with landmarks.** Chapters change setting every 2–4 minutes (calendar, palace, shore, forest, cave, Asia).
6. **Emotion is placed on a human choice**, not on a stunt: the exile night, the despairing Hanuman, the mountain lifted out of love.
7. **Music and silence carry the devotional beats**; narration stops for them.
8. **One ask at the end** (a comment question), plus one share ask.

## Patterns deliberately not copied

- Politics and attacks on groups (Rathee's second half): off-brief for a devotional watch.
- Claims that only a local tradition makes (footprints, meteor craters, unnamed herbs found only in one place): untested; omitted.
- Mid-roll sponsor reads and end-of-video link dumps: they cost watch time and conflict with the one-ask rule.

## Retention design applied

- Open loop at 0:00 (the rings) closed at ~16:20, so the ring story is the payoff, not an aside.
- A second open loop (calendar answer) closes at 3:00.
- Tonal reset every chapter: number-heavy chapters are followed by a story chapter.
- Honesty beat in the middle (what carbon dating can and cannot say) to build trust before the emotional peak.

## Process notes

- Costs: 15 vidIQ credits (one search, two transcripts). No video generation, no TTS, no render.
- The `yt-script` rules (hook options with scores, `[ON SCREEN]` per beat, runtime at 150 wpm) were followed except that Hindi scoring is not meaningful.
- Next step if the operator approves: native-Hindi review, fact checks listed in [research.md](research.md), then Chirp 3 HD narration and a visual plan (illustrated stills with slow camera motion, see `examples/longform_styles/README.md` on the longform-styles branch).
