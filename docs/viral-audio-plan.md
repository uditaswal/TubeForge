# Viral reels dramatic audio

## Cue layer

**IMPLEMENTED.** The shared media layer derives dramatic cues from timed scene-plan beats. Mixer integration and listening review are **NOT STARTED**.

- After narration alignment, project each reviewed beat onto the absolute audio timeline as a `TimedBeat`. Resolve word anchors using the existing alignment, and carry over the explicit `dramatic` tag. Older plans without that tag produce no cues.
- Use an impact for a reveal, a riser when the beat marks the start of a build, a duck to make room for a line, or a brief music dip for a silence beat. Impacts and risers also generate a duck. Intensity is a value from 0 to 1. Start with sparse placements and choose the effect by what happens on screen.
- The optional mixer config key `penguin_club_studio_stinger_path` takes a path to the operator-supplied **Penguin Club Studio** sting. Resolve it once and derive brand cues only when it resolves to a file. Missing files skip silently and the integration review records the sting as skipped. No brand asset is supplied with this change.

## Wiring into the shared mix

In `media/mix.py`, apply the cue envelope along the sample axis of the bed returned by `mastering.place_bed`, after voice-keyed ducking and level matching. Apply the same envelope to both stereo channels. The envelope reaches its target at the cue, holds for 120 ms and releases over 300 ms. A full-intensity duck adds 8 dB of attenuation. A full-intensity silence beat briefly mutes the bed. Overlapping cues use the lowest gain at each sample. Leave the voice stem intact so a silence beat can use an existing pause without inserting or moving speech.

Place approved effects and the optional sting at their cue times on the same sample clock. Scale them by intensity, trim their tails to the output duration and check their combined level under speech. Audit repeated or co-timed effects in the listening pass. Feed the summed mix through the existing `mix.master_or_glue` and `finish` paths. Record realized cue times, cue intensity, applied assets and hashes, and any skipped sting in the review evidence. Preserve cancellation, atomic artifact promotion, and exact-artifact approval.

## BGM sourcing

| Option | Use in the final phase |
| --- | --- |
| Separate BGM from reference reels | Analyse the private local references one at a time for bed changes, dynamics and cue placement. Listen for speech bleed and separation artifacts. Reuse a separated bed in an export only with documented rights to that music and intended use. |
| Licensed library | Use Openverse to find candidate audio or use the real-sound workflow with licensed local recordings. Confirm the licence at the source for edits, intended distribution and attribution. Save the creator, source, licence, attribution and asset hash with the selected file. For Mahabharata reels, check the local intake catalog in `AGENTS.md` and audition filename-derived matches. Use the existing synthesized bed when no reviewed track fits. |

## Final-phase integration and listening

- [ ] After operator go-ahead, review reference reels one at a time under the host memory limits. Record the timing patterns that justify cue placement.
- [ ] Integrate the timed beat projection and shared mixer hook. Run focused tests for legacy plans, missing and supplied sting files, no-bed mixes, mono and stereo beds, and master/finish handoff.
- [ ] Render one reviewed reel. Compare the same excerpt with cues off and on at matched playback loudness. Listen through on headphones and a phone speaker. Check that speech stays clear, cues land on the intended words or actions, dips recover smoothly and the sting has room when present. Check that the encoded ending resolves without a cut-off tail.
- [ ] Apply the Shorts contract referenced by `AGENTS.md` in the [short-form rulebook](SHORT_FORM_VIDEO_RULEBOOK.md) and implemented by the [shared spine](render-spine.md). Master toward −14 LUFS integrated, with the shared master aiming for −2.0 dBTP headroom. Measure the encoded AAC MP4 and require −15 to −13 LUFS integrated and ≤ −1.5 dBTP.
- [ ] View the encoded contact sheet, run `qa_check.py`, and record cue timing, loudness, listening findings and asset provenance for the exact artifact. Submit for operator review before any release.
