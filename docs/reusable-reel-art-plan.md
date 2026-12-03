# Reusable devotional reel artwork

Status: VERIFIED for the static-art and repeat-build scope. Creative direction awaits operator review; animation is NOT STARTED. Branch: chore/shared-agent-skills. Subject: the accepted “हनुमान जी ने पूरा पर्वत क्यों उठाया?” story; no narration changes.

1. Author one layered devotional vector composition. Outcome: a stronger, dignified still of Shri Hanuman ji carrying the mountain in a 9:16 reel frame. Acceptance: inspect the actual 1080×1920 image plus face/hand crops for anatomy, identity, lighting, mountain support and phone-size readability. Evidence: source SVG parts, scene map, PNG and review notes. No video, audio, model calls or production replacement.
2. Make reuse concrete. Outcome: a small deterministic recipe composes the same source assets without redrawing. Acceptance: two independent builds produce identical SVG/PNG hashes; an alternate lighting recipe retains the exact character/mountain source hashes. Evidence: build manifest, reproduction command, compact usage card and animation anchor metadata. No new production renderer or arbitrary-pose claim.
3. Review and publish. Outcome: operator-reviewable feature branch. Acceptance: SVG/scene validation, actual artifact inspection, source hygiene and commit hooks. No dev merge.

Token budget strategy: author the character once, keep geometry in versioned assets, use an asset ID plus a short JSON recipe for subsequent scenes, and load the small usage card instead of the entire shared skill collection. Record recipe bytes; do not invent provider token/cost measurements. Coding-agent usage is still incurred. Complex new character poses require additional art work.

## Acceptance evidence

- Final artifact: examples/reel-art-hanuman-ji/previews/artwork.png (1080×1920); two lighting studies in contact-sheet.png.
- Authored source components, ASSET_CARD.md, two recipes and rig.json retain reusable parts and attachment constraints. No complete-rig or arbitrary-pose claim.
- Plan validation passed; final SVG/scene validation passed with zero errors/warnings; exact-artifact inspection included composition, face and supporting hand.
- Two final builds matched SVG/scene/PNG bytes; dawn reused exact source hashes. Evidence and actual measured times (1.297/1.318 seconds) in previews/reuse-check.json. Sixty-one-byte moonlit recipe; no fabricated provider token/cost savings.
- No paid/model calls, browser/WebGL, video, application renderer change, TubeForge suite or dev merge. All previews remain drafts for operator review.
- Next: operator chooses whether this graphic illustration direction meets the reel's art bar; animation requires its own implementation and real-artifact acceptance.
