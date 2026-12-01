# Watermark

Status (1 Dec 2026): **IMPLEMENTED; unit-, ffmpeg- and browser-checked; not yet seen on a real phone.** Off by default.

## What the operator sees
Settings → **Watermark**. A switch (off), the text, where it goes, how strong, and a live preview that shades the areas the phone apps cover.

- **Text.** Defaults to the connected YouTube channel's name: ticking the switch with an empty box fills it in, and "Use channel name" does the same on demand. Edit it freely (up to 40 characters, one line, Hindi works). Turning it on needs some text.
- **Where.** Nine places (top/middle/bottom × left/centre/right) or **Moving corners**, which uses a different corner in each scene so cropping one corner of a re-upload does not remove it from the whole video.
- **Strength.** Subtle (the default: 3 % of the width tall, 42 % opaque, soft shadow) or Normal (4.2 %, 70 %).
- The choice is saved in `data/config/watermark.json` (who and when; the last 20 changes are listed). It applies to the next video produced. A job that already started keeps what it started with.

## What it covers
| Pipeline | Behaviour |
|---|---|
| Story (the approved look) | drawn in the same ffmpeg scaling pass as the picture (no extra encode); snapshotted into the job's `render_options.json` when the job is set up, so a later Settings change cannot alter an approved preview |
| Kahani | one extra video-only pass after the picture is drawn, before the audio is muxed |
| Docu (command line) | `--watermark` (the Settings choice) or `--watermark-text TEXT --watermark-position P`; one extra video pass |
| Classic Story look | the Settings placement when it is on; otherwise the old small name in the top margin, exactly as before |
| Clips, Live clips | **not covered** (they cut existing footage; a separate decision) |

A Studio video's own "channel name on the video" box replaces the text for that video. With the switch off, that box still works as it always did (a typed name is explicit), now also in the Story look, which used to ignore it.

## Safe placement (an assumption, not a platform rule)
Marks sit inside a conservative safe box so the platform interface does not cover them: portrait keeps 12 % clear at the top (platform bar), about 20 % at the bottom (title, caption, progress; the Story look's own captions end at 76.6 %, so a bottom mark sits just under them) and 14 % on the right (action buttons), 6 % on the left; landscape keeps 4-8 % margins. Verify on a real phone with one video; the preview shows the zones, a real screenshot proves them. "They can't be cut off" means two different things and both are handled in different ways: the platform UI covering it (safe box) and someone cropping a re-upload (moving corners). A determined editor can still remove any watermark; this raises the effort, it does not prevent it.

## Code
`src/tubeforge/media/watermark.py` (config store, resolve, geometry, text image, ffmpeg overlay, preview), `api/watermark_ui.py` (panel and `/api/watermark`, `/api/watermark/preview.png`), hooks in `rendering/shorts/story.py`, `layout.py`, `pipeline/reference_short.py`, `pipeline/orchestrator.py`, `pipeline/kahani_short.py`, `docu/run.py`. Tests: `tests/test_watermark.py`. A new renderer must call `watermark.resolve()` / `for_options()` and `apply()` or `overlay_filter()`; never draw a mark of its own.

## For the series layer (Codex)
Series profiles and Batch plans do not carry a per-profile watermark yet. The Settings choice already applies to every Story and Kahani video they produce. Codex's `StudioCreativeOptions.channel_watermark` can later become a per-profile text override that feeds `ContentRequest.channel_watermark` (already honoured); a per-profile position would need a `watermark_position` field and a `for_options` argument.
