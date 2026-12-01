# Watermark

Status (1 Dec 2026): **IMPLEMENTED; unit-, ffmpeg- and browser-checked, one real Story render inspected; not yet seen on a real phone.** Off by default.

## What the operator sees
In **Studio**, in the form where a video is created: **Watermark (optional, off by default)**. It is chosen per video, not in Settings.

- **Switch.** "Add a watermark to this video", always off when the page loads.
- **Text.** Defaults to the connected YouTube channel's name: ticking the switch with an empty box fills it in, and "Use channel name" does the same on demand. Edit it freely (up to 40 characters, one line, Hindi works). The text is required once the switch is on.
- **Font.** Inter, Roboto, Open Sans, Montserrat, Poppins, Oswald, Playfair Display, Bebas Neue, Anton (open-licence files bundled with the app; `src/tubeforge/assets/fonts/watermark/FONTS.md`).
- **Colour.** The colours the videos already use: white, cream, soft grey, cyan, amber, gold, green, red, dark navy.
- **Boldness.** Light, Regular, Medium, Bold, Extra bold (a real weight axis or the nearest real font file; Bebas Neue and Anton have one weight, so the control is disabled for them).
- **Size.** 1.8 % to 6 % of the frame width (default 3 %), so smaller or larger.
- **Strength.** How solid it is, 15-100 % (default 45 %: soft).
- **Italic.** A slanted version of the chosen font (a shear in the renderer, about 12 degrees, for every font).
- **Where.** Nine places or **Moving corners**, which uses a different corner in each scene.
- **Preview.** A mock phone frame with the interface zones shaded, plus the text on a dark and a light background to judge the font and colour.
- The font, colour, weight, size, strength, italic and place are remembered in this browser for the next video; **the on/off switch never is**.

## What it covers
| Pipeline | Behaviour |
|---|---|
| Story (the approved look) | drawn in the same ffmpeg scaling pass as the picture (no extra encode); snapshotted into the job's `render_options.json` when the job is set up |
| Classic look | drawn with the chosen look; a text-only entry (no look) keeps the old small name in the top margin |
| Kahani | one extra video-only pass after the picture is drawn, before the audio is muxed; takes the job's own mark |
| Docu (command line) | `--watermark-text TEXT` plus `--watermark-position/-font/-color/-weight/-size/-opacity/-italic`; one extra video pass |
| Clips, Live clips | **not covered** (they cut existing footage; a separate decision) |

The choice lives in the request (`channel_watermark` + `watermark_style`, `domain/watermark_choices.py`), so a job carries exactly what was chosen; it is render-only and never part of script identity (changing a colour does not make a new script).
**Batch plans and series profiles do not have these controls yet**, so their videos have no watermark until the series profile carries one (Codex's side, below).

## Safe placement (an assumption, not a platform rule)
Marks sit inside a conservative safe box so the platform interface does not cover them: portrait keeps 12 % clear at the top (platform bar), about 20 % at the bottom (title, caption, progress; the Story look's own captions end at 76.6 %, so a bottom mark sits just under them) and 14 % on the right (action buttons), 6 % on the left; landscape keeps 4-8 % margins. Verify on a real phone with one video; the preview shows the zones, a real screenshot proves them. "They can't be cut off" means two different things, handled differently: the platform UI covering it (safe box) and someone cropping a re-upload (moving corners). A determined editor can still remove any watermark; this raises the effort, it does not prevent it.

## Code
`src/tubeforge/domain/watermark_choices.py` (the one list of fonts, colours, weights, ranges and the `WatermarkStyle` contract), `media/watermark.py` (fonts, drawing, geometry, ffmpeg overlay, previews), `api/watermark_ui.py` (the Studio fieldset and script, `/api/watermark/options`, `/preview.png`, `/sample.png`), hooks in `api/app.py`, `api/script_routing_ui.py` (the submit), `rendering/shorts/story.py`, `layout.py`, `pipeline/reference_short.py`, `pipeline/orchestrator.py`, `pipeline/kahani_short.py`, `docu/run.py`. Tests: `tests/test_watermark.py`. A new renderer must call `watermark.from_options()` and `apply()` or `overlay_filter()`; never draw a mark of its own.

## For the series layer (Codex)
Add the same fieldset to the series profile and Batch editor, store `channel_watermark` + `watermark_style` on the profile (Codex's `StudioCreativeOptions.channel_watermark` is the text; add `watermark_style: WatermarkStyle | None`), and copy both onto each episode's `ContentRequest`. Orchestrator, Story, Kahani and the classic layout already honour them. `window.watermarkStyle()` in `api/watermark_ui.py` is the form-side helper to reuse.
