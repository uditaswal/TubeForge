# Task for the Codex agent: overlays, effects and safer zoom in the documentary renderer

Work only in this worktree (branch `feat/mahabharat-longform`). Do not commit. Do not touch `data/`, `models/`, `config/longform/`, `docs/epics-history/` or `scripts/longform/` (another agent edits those). No network, no paid calls. Run tests with `PYTHONPATH=src:. TMPDIR=$HOME/tmp .venv-benchmark/bin/python -m pytest tests/test_docu_pipeline.py tests/test_chirp_voice_adapter.py -q`.

Package: `src/tubeforge/docu/` (schema.py, timeline.py, render.py, run.py) and `scripts/docu_make.py`. The existing film "ramayan-kab-hui" must re-render exactly as before when a plan has no new fields: every new field is optional with an empty default, and `ass_document` / `kenburns_filter` output must stay byte-identical for old plans (add a regression test comparing against the current output for a small fixed plan).

## 1. Schema (schema.py)
- `Scene.overlays: list[Overlay]` (default empty) where `Overlay` has `kind: Literal["place","calc","list","stat"]`, `lines: list[str]` (1-8 non-empty strings, each at most 90 characters), optional `at: float` (0-0.9, fraction of the scene's voiced time when the overlay starts; default 0.12) and optional `hold: float` (seconds it stays after its last line appears, default 2.5).
- `Scene.fx: list[str]` (default empty; each id `^[a-z][a-z0-9_]{1,30}$`).
- `DocuPlan.zoom: float | None = None` (0.0-0.2; None = the module default) and `DocuPlan.fx_notes: str = ""`.
- Image kind stays as is.

## 2. Safer zoom and framing (timeline.py)
- Add `SAFE_ZOOM = 0.07`. `kenburns_filter(motion, duration, ..., zoom=ZOOM)` takes the zoom as a parameter; `build` passes `plan.zoom if plan.zoom is not None else ZOOM` through to shots (add `zoom` to `Shot`, default ZOOM so old timelines compare equal). Keep `ZOOM = 0.14` as the default so old plans render identically. Reason: a 14% zoom or pan crops the edges of the picture; new plans set `zoom: 0.07`.
- `hold` motion must also never crop (keep as is).

## 3. Overlays as ASS (new module `src/tubeforge/docu/overlays.py`, plus an extension of `ass_document`)
Pure functions, no I/O. Input: the plan, `Timeline` (scene_starts) and the measured voice seconds per scene. Output: ASS `Dialogue` lines plus the style block lines. Use libass features only (the subtitles filter renders them): `\pos`, `\an`, `\fad`, `\t` (animated scale/blur/alpha), `\clip`, vector drawing `\p1` for panels and underlines. 1920x1080 play resolution.
Design (taste matters, it is a devotional film; palette saffron `#F2A33A`, gold `#E8C170`, cream `#F6ECD6`, deep indigo panel `#0B1230` at ~70% opacity; never pure white or pure black):
- `place`: lower-left card. Line 1 (place name) large in `OVERLAY_FONTS["place"]`, line 2 (state or one-line note) small in `OVERLAY_FONTS["body"]`; a thin gold rule that draws in left to right (animate `\clip` or scale), card slides 40 px and fades in over 0.5 s, fades out 0.5 s. Shown for the scene's start plus `at` offset, 5-6 s.
- `calc`: a centred panel on an indigo translucent rounded rectangle (drawn). Lines appear one after another spaced across the scene (the first at `at`, the last no later than 75% of the scene), each typed in with a fade/move; the last line (the result) is larger, saffron, with a brief scale pulse (`\t` 100%->112%->100%). Font `OVERLAY_FONTS["calc"]`. The panel stays `hold` seconds after the last line and fades.
- `list`: lines[0] is a heading (font `OVERLAY_FONTS["heading"]`, gold, with a drawn underline), lines[1:] are bullets in `OVERLAY_FONTS["body"]`, each preceded by a small drawn diamond bullet, appearing one by one, left aligned in a panel on the right third of the frame (so it does not cover faces that are usually centred).
- `stat`: one big number (lines[0], `OVERLAY_FONTS["calc"]`, very large) with a caption (lines[1]) below, centred in the upper third, fade and slow upward drift.
- Keep all text inside a 90 px safe margin, `WrapStyle: 2` for no automatic wrapping; shrink the font size by character count so a 90-character line still fits 1500 px.
- Constant `OVERLAY_FONTS = {"place": "Yatra One", "calc": "Teko", "heading": "Rozha One", "body": "Hind SemiBold"}` at module top (the operator may change names after checking installed fonts).
- Overlays must not overlap each other in time within one scene (stagger by moving a later one after the earlier one's end).
- `ass_document(chunks, chapter_cards, ..., overlay_lines=(), overlay_styles=())` appends them; with none given the output is byte-identical to today.

## 4. Effects layers (render.py, run.py, schema)
- FX are looping dark-background clips from a library folder with a `manifest.json`: `{"embers": {"file": "embers.mp4", "mode": "screen", "opacity": 0.55, "credit": "..."}}`. Modes `screen`, `overlay`, `normal`. New `src/tubeforge/docu/fx.py`: `load_manifest(folder)`, `filter_graph(...)`. In the shot render, when a shot's scene has `fx`, loop the fx clip (`-stream_loop -1` as a second input, trimmed to the shot duration, scaled/cropped to the frame, `format=yuv420p`) and combine with the Ken Burns output via `blend=all_mode=screen:all_opacity=...` (or overlay / normal). Several fx on one scene stack in order. Unknown fx id: a clear `DocuError` listing the manifest ids. When a scene has no fx the ffmpeg command line must not change.
- `run.run(..., fx_dir: Path | None = None)`; `scripts/docu_make.py render` gets `--fx-dir` (default none; if a plan uses fx and no dir is given, fail before any spending with a clear message).
- Add `credits` for each used fx to the description text (`Visual effects: <credit>` lines), only when fx are used.

## 5. Captions off but overlays on
`run.run` currently builds the ASS file only when `captions=True`. Build it when captions are on OR any overlay exists (chapter cards remain captions-only behaviour: no chapter cards when `captions=False`, as today). Pass `fonts_dir` so libass finds the fonts; `docu_make render` gets `--fonts-dir` (default none).

## 6. Tests (tests/test_docu_overlays.py and additions)
- Regression: old plan, ASS and Ken Burns strings unchanged (golden values taken from the current code before you edit).
- Overlay ASS: each kind produces Dialogue lines inside the scene window, within the safe margin, ordered, none overlapping; text with Devanagari and `{}` characters is escaped.
- Zoom parameter and fx filter graph strings; unknown fx id error; no-fx command unchanged.
- Plan JSON round trip with the new optional fields; old plan JSON still validates.
- Do not call ffmpeg in unit tests except one tiny optional smoke test marked to skip when ffmpeg is missing (a 2-second synthetic image, one overlay, one fx made by `-f lavfi color` so no asset is needed).

## 7. Report
Reply with: files changed, test results (exact pass counts), anything you could not do, and the ffmpeg commands your smoke test ran.
