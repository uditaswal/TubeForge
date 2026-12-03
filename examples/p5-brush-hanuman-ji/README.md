# Shri Hanuman ji — p5.brush still studies

Three respectful, devotional code-drawn compositions for **हनुमान जी ने पूरा पर्वत क्यों उठाया?**:

1. `?scene=choice`: similar herbs and a thoughtful Hanuman ji, corresponding to accepted scene 5.
2. `?scene=lift`: a rooted mountain lifted onto the raised palm, corresponding to scene 6.
3. `?scene=flight`: the mountain carried through the night sky, another treatment of scene 6.

Serve this directory locally and open `index.html` in a WebGL2 browser, adding the scene query. The default composes cached original p5.brush paintings with a fresh p5.brush detail pass; `?pass=paint` regenerates the underpainting. The genuine p5.brush **3.3.2 standalone** distribution is vendored locally with its MIT notice, pinned Git revision and SHA in `provenance.json`. It is the library's own standalone build, not a substitute watercolor filter or an image model. All subjects are drawn from original polygon, spline and brush geometry. It needs no network, model, image-generation key or input stock photo. See `design.md` for the visual direction and `sketch.js` for reusable parts.

These are asset/style experiments, not automatically approved replacements for the existing accepted video. Narration/source IDs were not revised. Exact scene bindings and the accepted plan checksum are in `provenance.json`.

## Bounded local capture

The Debian host has no GPU. On 1 December the operator explicitly approved a one-time software-WebGL exception for these **three still compositions only**. It does not lift the host's normal 3D/software-GL restriction. The capture script needs `--allow-software-gl` to allow that renderer; otherwise it refuses software GL. No video/audio encoder or animation loop exists here.

The acceptance command uses the existing `tubeforge-app:local` image, read-only example source, a dedicated output bind, no network, one CPU, 1800 MiB memory and one browser. For a newly authorized run, adapt the absolute paths:

```sh
mkdir -p data/tmp/p5-hanuman-stills/tmp
scripts/with_disk_tmp.sh timeout -k 15s 1050s docker run --pull never \
  --name tubeforge-p5-hanuman-ji-review --network none --cpus 1 --memory 1800m \
  --shm-size 256m --pids-limit 384 --user 1000:1000 --entrypoint node \
  -e TMPDIR=/app/output/tmp -e STILL_TIMEOUT_MS=180000 \
  --mount type=bind,source=/ABSOLUTE/TubeForge/examples/p5-brush-hanuman-ji,target=/app/demo,readonly \
  --mount type=bind,source=/ABSOLUTE/TubeForge/data/tmp/p5-hanuman-stills,target=/app/output \
  tubeforge-app:local /app/demo/capture.cjs --allow-software-gl
```

`STILL_WIDTH` selects native 540, 720 or 1080 pixels wide (default 720, corresponding to 720×1280). `STILL_TIMEOUT_MS` exposes the startup/navigation wait (30,000–600,000 ms, default 180,000). `STILL_BROWSER_LOG=1` enables browser diagnostics. Every run uses a unique profile, writable XDG directories and explicit cleanup; HOME is unchanged. A failed launch terminates the container instead of retaining an unowned Chrome handle. A container still being removed by Docker is not permission to kill another workload; inspect its stopped state and use a fresh task-only name if necessary.

The output manifest records image checksums, dimensions, seed, actual WebGL renderer and drawing timing. Render outputs/logs stay under ignored `data/`; source and small review previews can be versioned.

## How to use this for low-credit animation later

Keep p5.brush for art and texture, then reuse the existing HyperFrames/GSAP production spine. Paint reusable backgrounds/character parts once; articulate limbs, tail and cloth, move the mountain at the accepted lift cue, and reveal dust/roots/clouds as meaningful actions. Preserve character anchors and source bindings across episodes. Repainting a full watercolor scene on every video frame would spend unnecessary CPU; sliding one flattened image around would not meet TubeForge's visual-action bar.

The three PNGs can test art direction, identity and composition. They do **not** prove animation quality, lip/word timing, final video pacing or production render speed. Those need a separately requested integration/artifact review. Paid image/video-generation calls in this experiment: **zero**. Coding-agent usage and local CPU time still apply.

## Inspected still acceptance — 1 December 2026

**VERIFIED:** three 720×1280 PNGs, exact image/base/source hashes checked against `previews/manifest.json`. Inspected the contact sheet and enlarged facial crop: mukut, tilak, vanara identity and open mountain-supporting palm are visible; the mountain stays in frame and the palette is consistent. These are respectful watercolor draft studies. Facial detail and hand anatomy remain simplified; this does not establish production-ready character art or animation.

Full underpainting took 102.9 / 85.0 / 78.4 seconds per composition on one CPU. Reusing those paintings and adding the p5.brush details took 5.3 / 3.7 / 3.7 seconds, excluding browser startup. Cached inputs are whole compositions, not rigged transparent character parts. Actual future animation needs separately exported parts and its own acceptance render.

`STILL_PASS=paint` regenerates underpaintings; the default `compose` loads `painted-layers/`. The capture creates a transient internal loopback server for same-origin local textures and rejects other requests; the container has no external network. No fixed dashboard port is reserved. Review regenerated paintings before replacing the frozen inputs.

An earlier `docker run --rm` waited during Docker removal despite the process having exited 0 (PID 0). The final capture used explicit removal after exit and returned 0. Remove only the named task container after checking it is stopped: `docker rm tubeforge-p5-hanuman-ji-review`. Browser profiles are unique and cleaned up by the driver. No global Docker pruning is needed.
