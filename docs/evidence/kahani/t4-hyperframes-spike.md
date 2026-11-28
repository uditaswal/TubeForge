# T4: HyperFrames port spike (reel scene 4), 29 Nov 2026 — decision: GO

**What was tested.** Scene 4 of the Rani reel (the annexation confrontation: Rani, two officers, Union Jack, light shafts, embers, camera push and shake,
roar flash) rendered in HyperFrames 0.8.192 from the reel's own TSX, unmodified. `esbuild` bundles the scene with a 12-line `remotion` shim
(`useCurrentFrame`, `AbsoluteFill`); the page is the project's usual HyperFrames composition: a paused GSAP timeline with one `none`-eased tween whose
`onUpdate` calls `kahaniDraw(t)`, and every seek re-renders React synchronously, so the picture is a pure function of time (no `Date.now`, no rAF state).
Files: `src/tubeforge/assets/hyperframes/kahani/spike/`, driver `scripts/kahani_hf_spike.py`.

**Result.** `t4-side-by-side.jpg`: Remotion (left) and HyperFrames (right) at 0.5, 2, 4 and 6 s into the scene. Rig, expressions, light, rays, embers, flash, camera
and sword raise are equivalent at every time. The only differences are the caption and film grain, which the reel adds in its outer wrapper (not part of the scene).

| Measure | Value |
|---|---|
| `hyperframes check` | ok: lint 0, runtime 0, layout 0 errors (5 info findings), motion 0 (`t4-report.json`) |
| Render, draft quality, 1080x1920, 30 fps, 6.5 s | 37.6 s = **5.8 s of render per video second** (host load moderate; one worker) |
| Same scene, 2 s clip while Whisper and Kokoro were also running | 17.9 s per video second |
| Remotion reel for comparison | about 15 min for 55 s at concurrency 3 on a load-10-to-28 host (not like for like) |
| `hyperframes check` time | 37-61 s (it starts a browser) |

**Decision for T8.** Keep the rigs and scenes as TSX components and bundle each template with esbuild into one JS asset (React 18 plus the components, about 180 KB for
scene 4). A hand-written plain-JS `rig.js` is not needed. The bundle is a pure function of `t`, so frame-exact seeking works.

**Caveats.** (1) Transitions, grain, captions and the global fade are outside the scene and must be rebuilt in the composition (captions: T6; the Remotion `Transition` and
`Grain` are easy to port). (2) `hyperframes check` leaves a `warmCheck.js` helper and a headless Chrome alive for up to 5 minutes: the spike script stops them
(`pkill -f hyperframes/dist/warmCheck`); the worker's `cli.check` does not, so a long batch can accumulate them: add the same cleanup there (not done here).
(3) Needs `esbuild`, `react` and `react-dom` at build time; the worker image has only `hyperframes`. Either install them in the image or commit the built bundles.
