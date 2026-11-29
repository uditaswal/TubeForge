# T11 go-ahead request: first real kahani Short (nothing has been called)

Prepared 29 Nov 2026 by Claude. `AGENTS.md` requires the operator's go-ahead, with provider, calls and cost stated first, before any live writer call. This file is that statement; no call has been made.

## What would run
- **Provider:** the Claude user runner (`data/run/claude/claude.sock`), one **script call** in the new `m6-content-kahani-v1` profile (the Codex agent is building the kahani runner phase; T11 starts only when its tests are committed).
- **Calls:** 1 expected, 2 at most (the two-attempt allowance per exact request; a second attempt happens only if the first fails validation). No research call if two usable source URLs are supplied.
- **Cost:** about **$0.30** for one call (measured on 15 Nov for an exact-script run: 1 call, $0.30). Worst case about $0.60. The 24-hour cap (40 calls / $8) is nowhere near.
- **Everything else is local and free:** Kokoro Hindi voice, Whisper alignment, HyperFrames render (about 15-17 minutes on this host), mastering, QA.
- **No publishing.** The result stops in Day review; Approve stays your click.

## What I need from you
1. A **topic** (one of these, or your own). Each opens with a question and has a citable source:
   - "Hanuman ji ne poora Sanjeevani parvat hi kyun utha liya?" (Valmiki Ramayana, Yuddha Kanda; deity: calm respectful faces only)
   - "Bhishma ne kabhi shaadi kyun nahi ki?" (Mahabharata, Adi Parva)
   - "Ek chhote khargosh ne sher ko kaise haraya?" (Panchatantra, Mitrabheda; folk tale, no deity)
   - a history story, e.g. "Ek bakery ne poora London kyun jala diya?" (London Museum, Great Fire; needs a Hindi retelling check)
2. Two **source URLs** with readable excerpts (or say "research it" and accept one extra research call, about $0.20 more).
3. A one-word **go**.

## How I will check it afterwards (before calling it done)
Contact sheet viewed in full, `qa_check.py` with no FAIL, loudness -15..-13 LUFS and true peak <= -1.5, `scripts/audio_clarity_report.py` CER and speech-over-background inside the T3 thresholds, and the item present in `/batch/review` unapproved.

## Not part of this request
T3's listening verdict (yours), and Codex-owned tasks (T10 wiring, T12 paid TTS).
