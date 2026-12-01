# Reuse card — Shri Hanuman ji, mountain flight v1

Asset ID: `shri-hanuman-ji-mountain-v1`. One original, dignified flying pose; graphic devotional illustration. Use this card and the JSON recipe for reuse. Do not reload whole skill libraries or redraw the SVG geometry for each reel.

- Recipe: `recipes/moonlit.json` (61 bytes) or `recipes/dawn.json` (58 bytes).
- Build: `python3 examples/reel-art-hanuman-ji/compose.py --recipe examples/reel-art-hanuman-ji/recipes/moonlit.json --output data/tmp/my-reel-art`.
- Preview: `scripts/with_disk_tmp.sh .venv-code-art/bin/python agent-kit/skills/vector-illustration/scripts/render_svg.py data/tmp/my-reel-art/artwork.svg --output data/tmp/my-reel-art/artwork.png --width 1080`.
- Source geometry: `assets/`; hashes: `assets.json`; attachment/pivot notes: `rig.json`.
- Canvas 1080×1920, logical 540×960. Keep top 160 and bottom 320 output pixels available for reel overlays. No lettering baked in; exact captions stay in the existing pipeline.
- Reuse the source files, not a language-model description of their shapes. Source changes require deliberate hash refresh and renewed visual review.
- Future motion uses HyperFrames/GSAP. Move raised arm and mountain together; review limb joins and masks before articulation. These are grouped SVG parts, not a finished character rig.
- New poses/expressions need drawing and review. Still acceptance grants no video or publication approval. No image-model calls; coding-agent token usage still applies.
