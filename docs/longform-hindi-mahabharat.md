# Hindi long-form: Mahabharat and Krishna's age (worked example 2)

Second film on the documentary pipeline (first: `docs/longform-hindi-ramayan.md`, same recipe for voice, images, import). This page records what is new.
Claims ledger and unverified items: `docs/epics-history/hindi-mahabharat/research.md`.

## What changed in the engine
- **Safer framing.** Plans can set `"zoom": 0.07` (default stays 0.14, so old plans render byte-identically). The image style prompt carries a framing rule: complete subject, comfortable distance, margin on every side, no close-ups. The Ramayan palm-leaf crop came from a close-up prompt plus 14% zoom.
- **On-screen cards** (`src/tubeforge/docu/overlays.py`, ASS through libass, no browser): `place` (name card), `calc` (lines revealed in turn, result in saffron), `list` (panel with bullets), `stat` (big number). Fonts: Yatra One, Teko, Rozha One, Hind SemiBold, in `assets/docu-fonts/` (OFL), passed with `--fonts-dir`. Cards render with `--no-captions`.
- **Effect loops** (`fx.py`): `--fx-dir` with a `manifest.json` (`file`, `mode` screen/overlay/normal, `opacity`, `credit`). Credits are appended to the description. Used here: Pixabay ember and dust loops (Pixabay Content License, free for commercial use).
- **Authoring syntax** (`scripts/longform/build_plan.py`): after an `@ images` line, `> place A | B`, `> calc l1 | l2`, `> list heading | item | item`, `> stat N | caption`, `> fx id`. Paragraphs over 55 words are split automatically at a sentence end.

## How it was made (7 Dec 2026)
1. Research and ledger, then `config/longform/mahabharat-krishna-yug/{script.txt,images.json}` (86 image prompts, 123 scenes after splitting).
2. `build_plan.py` → plan; `docu_make.py images --provider codex-sheet` (8 runs, 86 images); contact sheets viewed: all wide, full subjects, no lettering.
3. `docu_make.py render ... --tts google --max-chars 30000 --no-captions --fx-dir data/docu/fx --fonts-dir assets/docu-fonts`.
4. Imported with `docs/manual-imports-20261207-mahabharat-krishna-yug.json`.

## Upload package

The ASS contains the on-screen cards and effects graphics. The separate `captions.srt` has 361 Hindi narration cues, estimated by character count within the saved scene windows. See [documentary caption generation](generation-details.md#documentary-captions).

## Measured
4,303 words, 20,730 Chirp characters billed (cap 60,000), 227 shots, film 1,406 s (23.4 min) 1920x1080, 536 MB, mix −14.0 LUFS; render 65 min (3,919 s). Overlay frames inspected at full size: cards are legible, no cropped pictures seen in the contact sheets.

## Not measured / limits
Nobody listened to or watched the film in full. Hindi pronunciation of numerals and names unchecked by a native speaker. The "fast similar photos" stop-motion idea was not attempted: image models do not hold identical layouts across frames, so it would look like flicker; ember/dust loops give the motion instead. Water/wind loops were not found in a dark-background form suitable for screen blending.
Tuning after the first smoke test: glyph-width estimate was too conservative (text tiny); now 0.6 em per Devanagari code point, panel opacity 85%, list panel wider.

## Next-story ideas (not repeating Ramayan or Mahabharat)
Bhagavad Gita 18 chapters with a different visual grammar; Chanakya and the Mauryas; Krishna-to-Kali timeline as a map-led video; the Saraswati river.

## Flaws to fix in the next film (operator review, 7 Dec 2026)
1. **Show the real thing.** When the narration names a modern person or scientist (Lal, Achar, Rao), a real place (Bhishma Kund, Jyotisar's marble chariot where people read the Gita) or a real object, show a picture of it, not only a generic painting. Use a licensed stock/Openverse photo with credit, or an AI image of the specific place, as a framed inset (not full screen). Label AI likenesses of living people as illustrations.
2. **Image sharpness on a laptop.** codex-sheet panels are about 836x470 and are upscaled to 1920x1080, so stills look soft; the video bitrate is also modest (2.8 Mbps). Next time use single-image calls for hero scenes and raise the encode quality.
3. **Delivery.** Full-resolution file: `data/docu/<name>/final.mp4` in the checkout; hand the operator an `scp` command.

## Rule from operator review: no padding (7 Dec 2026)
The chapter "वे कथाएँ जो हर भारतीय के मन में हैं" (Draupadi, Karna, Ekalavya, Abhimanyu retellings, around minute 12–13) was filler: it has no link to the question the film asks, and the viewer hears unrelated story recitation. Wrong call. If the evidence-led script is shorter than 20 minutes, ship it shorter. Every scene must answer the title question or set up a later answer; story retellings only when they carry a claim (date, place, evidence). Cut length before adding stories.
