# Long-form animation study

This 16:9 study explains why ships climb at the Panama Canal. It uses original 2D art and three narrated beats. The map and elevations are schematic.

| Beat | Look | Motion |
| --- | --- | --- |
| Approach | Ink-and-grain atlas | Reveal the route and follow the route marker to the lake |
| Pilot insert | Layered paper-cut character and bridge | Move the head and arm separately over a held background |
| Operation and crossing | Paper engineering cutaway | Close gates, show flow through a culvert, raise the floating ship, then follow the elevation profile |

Historically's [The Gulf Wars](https://www.youtube.com/watch?v=W-ESFApYxvA) alternates illustrated characters, setting changes, maps and typographic punchlines. That structure inspired the treatment here. The study uses its own narration, artwork and audio. Engineering source: [Panama Canal Authority, design of the locks](https://pancanal.com/en/design-of-the-locks/).

## Reproduce

Activate a project Python environment with Pillow, NumPy and SoundFile, FFmpeg with libx264, and the Debian DejaVu fonts. Put the three corresponding mono 16-bit WAV recordings from [narration.txt](narration.txt) in the output directory as `voice-1.wav`, `voice-2.wav` and `voice-3.wav`.

```bash
PYTHONPATH=src scripts/with_disk_tmp.sh python \
  examples/longform_animation/render.py artifacts/longform-animation
```

The script has no network path. It derives paragraph boundaries from the WAVs, generates the picture frames on the CPU and calls TubeForge's shared audio resampling, mastering and finish stages. The sample voice is Google Cloud Chirp 3 HD Charon. Music and effects are intentionally absent for this animation comparison.

## Scale in phases

1. **Style study.** Compare original maps, paper-cut actors and diagrams in one export under a minute. Evidence is the output, its contact sheet, encoded measurements and full decode. Dashboard and production changes are outside this phase.
2. **15-minute pilot if commissioned.** Build a small cast with reusable poses, a room kit, map layers and a few diagram templates. Use maps when the geography changes, actors when a named person makes a decision, and diagrams when a mechanism needs explanation. Change the composition on story beats. Render one chapter at a time and cache pictures separately from audio, so a voice edit does not require rebuilding every shot. Start with 720p/30 fps. Acceptance requires one full watch/listen, captions checked against narration, measured render time and peak memory, and a successful resume with identical completed chapters. Dashboard integration stays outside this pilot.
3. **Hour-long qualification.** Only after the pilot, render a segmented 45–60-minute episode on this host while capturing peak memory, elapsed time and disk usage. Check joins and audio levels across chapters. Inspect the complete export for repetition and watchability. A longer runtime and audience retention cannot be inferred from this sample.

Pillow/FFmpeg suffices for atlas drawing, masks, cutouts, stepped diagrams and deterministic frame export. GSAP could make authoring and previewing pose or camera changes easier when a browser timeline is useful. Use CPU 2D for this host.

## Sample evidence

- H.264 1280×720 at 30 fps, AAC 48 kHz, 31.918 s. Full FFmpeg decode completed. Wall time for the successful audio master, picture render and mux was 23.9 seconds on the Debian host.
- The 12-frame contact sheet showed the route marker, bridge insert, gate closure, rising water and crossing profile in order. No title or label clipping was seen in the sampled frames. Animation is timed to paragraph durations and approximate intra-paragraph cues.
- Encoded loudness −14.93 LUFS and true peak −2.38 dBTP. The video QA script gave six passes and one warning for the missing publishing thumbnail. Full listening review and caption timing were not performed.
- Three Chirp requests synthesized 543 characters. At US$30 per million characters that is about $0.0163 before any free allowance. Billing was not queried.
- Final SHA-256 `6f70ebf0aee27ada5338627fbb7c9cf946a6ba5f692f9a40cec`. The original local export and WAV inputs were removed with the experiment worktree. Reproduction needs new WAV inputs. The render command above writes new artifacts under the ignored directory.
