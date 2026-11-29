# Dharma Darpan: Reel 01 (image format)

Branch `feat/dharma-darpan-reel` (from `dev` 5f76f73). Source: the operator's Dharma Darpan production pack, Scene 01.
Status: **IMPLEMENTED, first cut rendered, not yet watched by the operator. Nothing is approved or published.**

- Format A (done): ten 9:16 images made by Codex CLI in the pack's master style (realistic 3D, antique gold / earthy brown / saffron /
  midnight blue, no text), Hindi narration (Kokoro `hm_omega`, Devanagari so it is read correctly; the Hinglish text is in
  `data/docu/dharma01/script-hinglish.md`), slow zooms and pans, an original music bed, no captions. 70.8 s, 1080x1920, 25 fps.
- Audio evidence: -14.69 LUFS, TP -1.99 dBTP, speech over background 15.85 dB, Whisper small CER 0.183
  (Rani reel accepted at 0.159-0.196, `docs/evidence/kahani/audio-ab.md`). The voice alone is compressed before the bed is placed.
- Command: `scripts/docu_make.py render --portrait --no-captions --allow-short --min-seconds 55 --max-seconds 95 --plan ...`
- Format B (not started): the same reel in the kahani engine style (the Rani look). The engine's vocabulary has no cosmos, gurukul,
  sage or temple-steps scene, so it needs new art (`reels/`) and schema values first; see HANDOFF.
