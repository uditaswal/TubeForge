# Dharma Darpan: Reel 01 (image format)

Branch `feat/dharma-darpan-reel` (from `dev` 5f76f73). Source: the operator's Dharma Darpan production pack, Scene 01.
Status: **IMPLEMENTED, first cut rendered, not yet watched by the operator. Nothing is approved or published.**

- Format A (done): ten 9:16 images made by Codex CLI in the pack's master style (realistic 3D, antique gold / earthy brown / saffron /
  midnight blue, no text), Hindi narration (Kokoro `hm_omega`, Devanagari so it is read correctly; the Hinglish text is in
  `data/docu/dharma01/script-hinglish.md`), slow zooms and pans, an original music bed, no captions. 70.8 s, 1080x1920, 25 fps.
- Audio evidence: -14.69 LUFS, TP -1.99 dBTP, speech over background 15.85 dB, Whisper small CER 0.183
  (Rani reel accepted at 0.159-0.196, `docs/evidence/kahani/audio-ab.md`). The voice alone is compressed before the bed is placed.
- Command: `scripts/docu_make.py render --portrait --no-captions --allow-short --min-seconds 55 --max-seconds 95 --plan ...`
- Format B (done, first cut): the same reel drawn in code in the Rani engine's flat-vector style, `reels/dharma-darpan/src` (React/SVG,
  rendered by HyperFrames through the existing `kahani` bundler). Seven new scenes: cosmos with a travelling golden light, turning
  nebula, Earth under a sunrise limb, Himalaya dawn panning down to a river valley with temples, manuscripts by an oil lamp then a
  banyan gurukul with the sage and students, the sage in close-up, a student climbing temple steps to a sunrise and the Dharma Darpan
  logo. No captions. It uses Format A's narration, music and scene timings, so both versions are the same length (70.8 s) and sound
  identical: `scripts/dharma_reel_render.py --run data/docu/dharma01 --out data/docu/dharma01/drawn ...` (about 9 min, one Chromium
  capture at a time). `--build-only` plus `~/tmp/dharma_stills.py` gives stills in seconds for design checks.
- Limits, honestly: the drawn figures are simple (the sage and students are flat shapes, the student is seen from behind only), the
  Earth's India is a stylised teardrop, and nothing was added to the Rani schema: this reel does not go through `KahaniPlan`, so it is
  not a Batch plans job yet. Review both files before choosing which style to continue with.
