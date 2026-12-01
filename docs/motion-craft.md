# Motion craft for reels and Shorts scenes

Distilled on 1 Dec 2026 from the MIT-licensed `bang-motion` skill (Bang Tutorial, v1.19.0; its `references/anti-ppt.md` and
`techniques.md`). The skill itself was removed from the production skills folder (it was 2.4 MB of Indonesian-language docs, gallery
images and an After Effects bridge that nothing in TubeForge uses; the full copy stays in the author's repository and, on the
operator's machine, in the global Claude skills). Only what carries over to our renderers is kept: Kahani reels (React/SVG, GSAP, HyperFrames)
and Story scenes. Read it before designing or reviewing a new scene or reel look. It is craft guidance: judge by looking at frames.

## Why

A model's default is to arrange *information* (title, explanation, evidence). Good motion *states one thing per shot* and lets movement
and sound carry the feeling. A film whose scenes are swapped like slides is a slideshow however good each frame is.

## Rules

1. **One shot, one statement.** A caption or on-screen line of five words beats a full sentence. A claim needing more than six words
   becomes two scenes or a visual (icon, number, object).
2. **Attention order inside a scene:** the line first, the main object next, the detail last. Never the reverse.
3. **One world, not a deck.** Scenes change because the camera or the world moves, not because one block fades out and another fades in.
   Check: if every cut uses the same fade, the same push or the same bump, it is a template.
4. **A camera rig that moves the whole world** unifies separate scenes into one film. Give the world a slow, never-jerking drift
   ("camera breathing") as a base layer, and use clear shot-size changes (wide, medium, close-up on what is being told), not a
   barely visible 3 % zoom that leaves the film static.
5. **The hero stays.** One subject present for most of the film (over 60 % of the duration) is what the viewer carries from scene to
   scene. In our reels the same centred figure with the same framing in every scene reads as static: change distance and angle.
6. **Backgrounds have at least two layers and always move** (drifting gradient, parallax, light, texture). They never compete with the
   subject: few, small, dim particles; dark pocket under text; no flat single colour start to finish; change the background with a
   visible cause (an object crossing the lens, a push to another plane), not at random.
7. **Transitions the way a motion designer does them:** overlapping choreography of elements leaving and entering, an object wipe
   (an element sweeps close to the lens and the scene changes behind it), or a fast zoom *only when motivated* (diving into a screen).
   Danger signs: a whip-pan that reveals the stage edge as a black gap ("page turn"), a sudden spin/yaw/zoom plus blur on every cut
   (that is a video-editor preset), light leaks everywhere (keep one for a special moment), giant flat colour blocks sweeping each cut.
8. **Movement is part of the sentence.** Push in to emphasise, pan to reveal step by step, pull back for a reveal, a small bounce for
   playful. Choose the move that means what the line means.
9. **Asymmetric timing.** Enter slow and firm (0.7-1.3 s, `power4.out`), exit fast (0.35-0.55 s, `power2.in`). Symmetric feels mechanical.
10. **Spend the expensive effect once or twice** (a per-word 3D pan, a logo build). Used everywhere it stops being special.
11. **Contrast is the cheapest production value.** When unsure, darken the background and enlarge the text. Glow belongs on objects,
    not on every title (clean white text with a thin shadow).
12. **Metadata is not content.** No package names, long URLs, version strings or footnotes on screen.

## Frame check (take a contact sheet, then ask)

- Could this frame be a corporate slide unchanged? Then redo it.
- Does the eye know where to look within 0.2 s? If not, remove elements.
- Hide all text: is the background still interesting but quiet? Both must be yes.
- Is something moving because the *camera* moves, not only because an element animates itself? Required at every transition.
- Do two scenes in a row share the same framing, the same entrance and the same exit? Change one of the three.

## Where it applies here

Kahani scenes (`reels/rani-lakshmibai/src/scenes`, `src/fx/Camera.tsx`) and any new reel template added through
`pipeline/registry.py`. The Rani reel's contact sheets (`docs/evidence/kahani/t11-contact-sheet.jpg`) show rule 5 failing: one figure,
one framing, one entrance across most scenes. Fixing that is a creative task for a real render, not covered by tests.
