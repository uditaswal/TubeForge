# Shri Hanuman ji — reusable reel illustration

A code-authored devotional graphic illustration for the accepted “हनुमान जी ने पूरा पर्वत क्यों उठाया?” story. The source uses purposeful SVG curves, layered color and gold detail. It is a different, sharper graphic direction from the earlier watercolor experiment. No image-generation model, paid API, WebGL, browser, video or audio was used.

Start with [ASSET_CARD.md](ASSET_CARD.md). It is the small repeat-use entry point; the full geometry and skill guides need not enter each future prompt. Source files are canonical; `previews/` is derived review evidence, not another authoring source.

## What is reusable

`assets/background.svg`, `character.svg` and `mountain.svg` are independently versioned and hash-checked. The character has semantic groups for head, crown, arms, hands, legs, tail, scarf, costume and jewellery. `rig.json` records candidate pivots and support relationships. `compose.py` uses standard-library XML to combine them; recipes select existing lighting treatments. The same character/mountain files serve both moonlit and dawn stills.

This is a **single authored flying pose**. The groups are not a skinned mesh or automatically poseable character. Before a future animation, split cloth elements where needed, add joint overlap masks and test attachments. The mountain and raised arm must travel together. Reuse the existing HyperFrames/GSAP production spine; this folder is an asset example, not a second video renderer or a connected TubeForge asset selector.

The artwork reserves the top 160 and bottom 320 pixels for optional reel text/UI; these are composition choices, not universal platform safe-zone guarantees. The subject and mountain remain in the central picture. No caption, title or narration change is baked into the artwork.

## Reproduce

Requirements: Python 3.10+ for composition, the isolated `.venv-code-art` environment for CPU PNG previews. Exact preview packages and setup are in `agent-kit/runtime/svg-preview-requirements.txt` and `agent-kit/README.md`.

```sh
python3 examples/reel-art-hanuman-ji/compose.py \
  --recipe examples/reel-art-hanuman-ji/recipes/moonlit.json \
  --output data/tmp/my-reel-art
scripts/with_disk_tmp.sh .venv-code-art/bin/python \
  agent-kit/skills/vector-illustration/scripts/validate_svg.py \
  data/tmp/my-reel-art/artwork.svg --scene data/tmp/my-reel-art/scene.json
scripts/with_disk_tmp.sh .venv-code-art/bin/python \
  agent-kit/skills/vector-illustration/scripts/render_svg.py \
  data/tmp/my-reel-art/artwork.svg --output data/tmp/my-reel-art/artwork.png --width 1080
```

Use a fresh output folder: the PNG helper intentionally refuses an existing output. `compose.py` writes only its named output files and rejects unknown assets/lighting/recipe fields. Asset hash changes fail before composition; update `assets.json` deliberately after a reviewed source edit. The recipe has no arbitrary code, asset paths or external requests.

## Validation and actual review — 1 December 2026

Static art and reproducibility: **VERIFIED**. Creative direction remains a draft for the operator; no production artifact is replaced or approved.

- Plan schema passed. Final bound SVG/scene validation: zero errors or warnings; no external images, scripts or resources. Native PNGs are 1080×1920.
- Two final independent builds matched byte-for-byte for SVG, bound scene and PNG. Dawn retained the exact background/character/mountain source hashes; only declared sky colors differed during composition. Evidence: `previews/reuse-check.json`, `manifest.json` and `assets.json`.
- Actual composition/contact sheet, enlarged face and hand crops inspected. Mukut, tilak, vanara features, sacred thread, gada and support contact are readable. Crown ornament and facial lines are sharper than the earlier watercolor. Removed a competing background halo, reduced the broad smile, separated the gada from the foot and moved a root away from the supporting palm.
- Limitations: deliberately stylized proportions and contour shading; not painterly realism. The face/hand stay simplified. The pose, joint masks, motion rhythm, captions and final animation have not been qualified as a reel. No animation/video quality claim follows from the PNGs.
- Measured local compose + validate + CPU PNG preview: moonlit 1.297 s, dawn 1.318 s. These are small still-preview measurements, not future video timing guarantees.
- The moonlit recipe is 61 UTF-8 bytes. This demonstrates a compact reuse request; it is not a provider-token count or dollar saving. First-time asset drawing used coding-agent tokens. Reusing exact files avoids asking a model to regenerate geometry; complex new poses still incur work.
- No TubeForge suite run, no application/wheel/pipeline change, no browser/watchers started and no dev merge.

For a reel, first review this art direction. Then build a short meaningful movement from the existing components through the production spine and inspect the exact resulting artifact. Do not repaint every frame or treat a pan across this single flattened PNG as finished character animation.
