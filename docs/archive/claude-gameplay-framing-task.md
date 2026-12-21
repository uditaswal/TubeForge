# Claude assignment: gameplay and facecam layouts

Assigned 25 November 2026. **NOT STARTED** until the new worktree is confirmed. Deliver the complete creator feature with real rendered evidence. Hold every commit for operator review: no merge, push, publication, paid model call or shared-stack restart. Do not abandon unfinished live work; report its branch/path and remaining work separately.

## Workspace and ownership

- New branch: `feat/clip-gameplay-framing`.
- Reserved worktree: `/home/uditaswal/docker/tubeforge/tubeforge-gameplay`.
- Exact base: `8c4e93cbe27657552ea8913af3e61dd4c4c04080` on the primary migration branch. Create a separate worktree from this commit; do not build on the held live/preset/upload branches.
- Read AGENTS.md, docs/HANDOFF.md, docs/clips.md and docs/peakcut-adoption-plan.md. This assignment explicitly authorizes Phase 6 work.
- Primary owns partial-download timing, source restoration, budgets, approval/publishing gates and later integration. Do not change youtube_source.py, youtube_proxy.py, revision_source.py, analysis_windows.py, ai.py, runner/protocol/budget code, clip_selection.py, clip_review.py or worker/lease implementation.
- Own dedicated gameplay framing modules and focused tests. You may make the required narrow additions to domain/clip_edits.py, api/clip_editor.py, api/clip_editor_ui.py, clips/video_utils.py, clips/services/video_service.py and pipeline/clip_revision_runs.py. Enumerate those shared edits in the handoff. Preserve auto/center behavior and immutable revision admission.
- Keep clips/ isolated from other TubeForge packages; engine access stays through pipeline/clip_runs.py. OpenCV remains below version 5.

## Creator outcome

The creator opens an existing gaming clip, chooses a gameplay layout, checks or adjusts the facecam crop, and renders a revision showing readable gameplay plus the intended camera view. A source without a webcam still has a useful gameplay layout. The exact framing choices survive restart and are used by the worker. Rendering never implicitly selects or approves the revision.

## Build in stages

1. **Inspect and define the framing contract.** Reuse existing media/reaction_layout.py and reframing.py rather than creating a competing renderer. The existing revision contract includes reaction, but the API/worker currently only execute auto/center: resolve that gap explicitly. Define supported layout modes and optional normalized source rectangles for gameplay/facecam. Validate finite coordinates, positive areas, source bounds and valid combinations. Document source-coordinate versus output-coordinate meaning. Defaults preserve existing admitted edits. Avoid a DB migration unless evidence proves it necessary; do not take reserved migrations 0037–0041.
2. **Conservative local webcam detection.** Build on existing local detection and sample across the clip. Check temporal consistency and source borders; reject misleading scoreboards, HUD panels, moving characters and weak evidence. Report confidence and the proposed rectangle, with an explicit no-camera outcome. Do not add writer calls, external vision APIs or silently downloaded model weights. A false confident camera crop is a failure, not an acceptable fallback.
3. **Actually compose the output.** Add a gameplay-first vertical composition with a camera region when present, plus a deliberate no-camera layout. Preserve aspect ratios and readable game action; avoid stretching or cutting off the selected camera subject. Keep captions and hook clear of the camera/game interface through the existing caption-placement machinery. A manual override bypasses automatic camera choice and reaches the actual FFmpeg composition. Keep audio normalization, exact source ranges, cancellation, atomic promotion and QA intact. Retain the render plan and chosen rectangles as evidence.
4. **Usable editor controls.** Add the gameplay layout choice and a source-frame crop preview with keyboard-operable crop adjustments, reset and explicit accept/apply behavior. Show auto-detection pending, proposed, unavailable and failed states truthfully. Automatic detection must not silently replace unsaved manual edits. Persist the accepted framing spec in the immutable revision request and identity so different crops cannot reuse an incompatible render. A crop change makes zero selection/writer calls. Reuse the navy UI, load the required design skill and inspect signed-in 390/768/1440 px screenshots. Every exposed option must execute; hide unfinished options.
5. **Prove the full workflow.** From an existing saved source, edit clip two's layout/crop, render through the leased worker and preview the result. Also exercise clip one and restart/resume. Select the revision only through the existing explicit selection path; the thumbnail must regenerate and approval must be obtained anew. Do not weaken or reimplement that path. Optional game hints may use the existing creator-guidance path; do not introduce an unapproved AI call to identify the game.

Write a short plan before each stage: outcome, acceptance, evidence and exclusions. Finish one coherent stage at a time.

## Acceptance evidence

- Three source classes: a genuine webcam over gameplay, a misleading scoreboard/HUD with no webcam, and gameplay without a webcam. Use clearly labelled controlled composites for deterministic detector tests and at least one retained real source where available. Do not describe synthetic fixtures as real creator evidence.
- Inspect opening/middle/end and transitions in playable renders/contact sheets. Include a small camera, off-center subject, camera disappearance, resolution changes where supported, and a source with no useful detection. Report actual limitations; do not promise universal game/HUD recognition.
- Manual crop overrides automatic proposals, is validated server-side, persists across restart and changes the rendered crop. Invalid/out-of-bounds specs and stale-base edits are rejected. Different framing specs produce distinct revision identities; identical repeated admission stays idempotent.
- Original final and sibling clip SHA-256 values stay unchanged. No re-analysis, new transcription or model selection call; make the AI transport raise on any access during saved-clip edit acceptance.
- Worker cancellation/retry does not publish a partial file or duplicate the revision. Respect the existing heavy-work lease for real renders; use disk-backed scratch and an isolated test DB/stack.
- Run standalone clip QA, inspect frames and listen to the complete test clips. Passing geometry alone does not prove readable gameplay, correct camera composition or captions.
- Run affected framing/revision/API/boundary tests after the final fixes. Keep existing auto/center fixtures passing. Retain signed-in screenshots, source/output hashes, accepted framing specs, render plans, QA and measured timing evidence.

## Handoff and exclusions

Deliver docs/clip-gameplay-handoff.md on your branch with actual worktree, base/final commits, shared file edits, interfaces, tests, artifact paths and unresolved issues. Distinguish IMPLEMENTED from VERIFIED. Do not edit primary HANDOFF or its ownership queue; the primary tracks this reservation.

Out of scope: wider timeline editing, source/download timing correction, live recorder changes, translation, account/rights changes, publishing, integrating other Claude branches, broad UI redesign and shared deployment. If the live-completion assignment is finished, include its actual branch/worktree/commit in your reply so the primary can update its separate queue accurately.
