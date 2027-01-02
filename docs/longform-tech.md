# Long-form tech videos (ProtoTech, 16:9)

Status: engine **IMPLEMENTED**. First video `observability-from-zero`: script written (99 beats, about 34 min estimated).
The first-5-minutes preview (c00+c01) is being made for operator approval **before** the rest is voiced or rendered.
Branch/worktree: `feat/longform-tech-observability` at `../tubeforge-longtech`.
Operator request (7 Dec 2026): English explainers for ProtoTech made by extending the tech-Short engine to native 16:9, with these parts:
- Codex whiteboard art;
- real logos, plus labelled mock UIs for products;
- modest sound effects;
- Google Chirp 3 HD narration;
- a black background with audio-reactive visuals.

This reopens "landscape" (frozen in HANDOFF) for this pipeline only.

## Files
| Path | What |
|---|---|
| `config/longform-tech/<video>/script.lf` | The script, the single source of truth (format below) |
| `config/longform-tech/<video>/spec.json` | Slug, voice, music, SFX dir, Codex art prompts, description credits |
| `src/tubeforge/pipeline/longform_tech.py` | Parse → Chirp per chunk → assemble → whisper align → cues → timeline → mix → QA |
| `src/tubeforge/rendering/tech/longform_kit.html` | 1920×1080 scene kit (all `K.*` builders), audio-reactive bars and glow |
| `src/tubeforge/rendering/tech/frames.py` | Shared with Shorts: Chromium screenshots → ffmpeg (size/start/end aware) |
| `scripts/longform_tech/make.py` | Stage runner (the repeatable recipe, no hand-coding per video) |
| `scripts/longform_tech/thumbnail.py` | 1280×720 thumbnail from spec `thumbnail` (headline, amount, waterfall spans); no paid calls |
| `scripts/longform_tech/dry_run.py` | Free preview: estimated timing → one still per beat + contact sheet |
| `assets/longform-tech/logos/*.svg` | Simple Icons 16.40.0 (CC0 data; trademarks belong to owners), `LICENSE.json` |
| `assets/longform-tech/shots/` | Real screenshots that are free to reuse (CC0 Grafana, Wikimedia Commons), credited on screen |
| `data/longform-tech/sfx/*.wav` | 16 earshot-made SFX (git-ignored data): tap error sms whoosh thud low click key tick rise tear shred alert crack fizz soft |
| `tests/test_longform_tech.py` | Parser/chunker/cue tests; every script SFX cue must be a known sound |

Thumbnail look (operator references, rules and examples): [thumbnail-style.md](thumbnail-style.md).

## Recipe (run from the worktree)
```bash
export TMPDIR=$HOME/tmp; PY="PYTHONPATH=src .venv-benchmark/bin/python"
# 1. free: check every scene looks right (fix kit/script, repeat)
$PY scripts/longform_tech/dry_run.py config/longform-tech/observability data/longform-tech/dry --art data/longform-tech/observability/art
# 2. art (Codex, one image per call, catalogued; skips names that already exist)
$PY scripts/longform_tech/make.py config/longform-tech/observability data/longform-tech/observability --stages art
# 3. paid voice + align + render + mix + mux for chosen chapters (Chirp is cached per chunk: edits re-bill only changed chunks)
$PY scripts/longform_tech/make.py config/longform-tech/observability data/longform-tech/observability --chapters c00,c01 \
    --stages check,voice,align,frames,audio,mux,describe
# 4. thumbnail (free, from spec "thumbnail")
$PY scripts/longform_tech/thumbnail.py config/longform-tech/observability data/longform-tech/observability/thumbnail.png
```
Outputs in the work dir: `voice.wav`, `timeline.json`, `captions.srt` (upload to YouTube; captions are not burned in),
`chapters.txt`, `description.txt` + `tags.txt` (from spec `youtube`, `website` links, `music[].credit` and `description_extra`), `final.mp4`, `qa.json`.
The optional `website` stage (or `scripts/website_content_cli.py`) exports a validated local ProtoTech companion article, lab configs, quiz JSON, and Learn course manifest entry under `data/website-content/<slug>/` (`docs/prototech-website-content.md`).
The frames stage reuses `video.mp4` only when it is newer than `timeline.json`; the audio stage always remixes when listed.
QA fails a final whose length differs from the timeline by more than 1 s.

**Picture style:** a new video sets `"art_style": "white-editor"` in `spec.json` (white editor-style pictures, approved 1 Jan 2027; rules in
`ART_STYLES`, `pipeline/longform_tech.py`) and each `art` entry says only what the scene shows. `"board_style"` still overrides it. Look at
every picture: generation can add text or imply a result the tests did not show.

## Script format (`script.lf`)
```
## c02 | Logs from zero              ← chapter id | title (chapter banner + YouTube chapter)
@code {"title":"logger.js","lang":"js","code":"...","hl":[[4,"error"]],"sfx":{"error":"error"}}   ← hl: [line, spoken word]
Narration until a blank line. [pause short] [pause] [pause long] become 0.35/0.7/1.2 s silences.
```
- `"at":"word"` anywhere in the params: the reveal happens when that word is spoken. Python resolves it to `_t` (or `_ts` for lists) in seconds from the scene start.
  Never name a param `_t`. `t` is free for text.
- `"sfx":{"word":"cue"}` plays a cue on that word; `"^"` means the scene start. The cue must be one of the 16 sounds (the test enforces this).
- Chirp rejects bracketed notes; only the three pause markers are allowed. Chunks are cut at sentence ends to ≤ 55 words (Whisper clips ≤ 30 s).

Scene kinds: title, stat, bullets, compare, code, term, table, image (whiteboard art with yellow labels, `pos:[x%,y%]`),
shot (scrolling real screenshot with credit), phone, noise, span, waterfall, anatomy, logos (grid/rows/big/strike), flow (presets `payment`, `otel`;
options reveal/path/pulse/q/token/broken/async), pct (p50/p95/p99/avg), explode, redact, mockui (tiles/suite/workflow, always labelled
"illustrative mock · not the real product UI"), timeline2.

- `chat`: a mock conversation labelled “illustrative mock - not a real transcript.” Each message takes `who` (`you` or `ai`), `t` and optional `at`.
  The optional `stamp` takes its cue from the scene's top-level `at`, which is resolved after the message cues. Without a matched cue it lands after the last message.
  `@chat {"h":"Ask for the trade-off","msgs":[{"who":"you","t":"Can we queue it?","at":"queue"},{"who":"ai","t":"Only if retries are safe.","at":"retries"}],"stamp":"CLAUDE SAID SO","at":"verdict"}`
- `steps`: each `items` entry takes `t`, optional `sub` and optional `at`. Its number and text appear on the cue, then the check mark draws.
- spec `"theme": "motion"`: near-black navy with a drifting aurora, dot grid and network, teal accents and amber board tape.
  The six-scene, art-free demo uses the regular still renderer.

```bash
scripts/with_disk_tmp.sh env PYTHONPATH=src ../Youtube_Video_Producer/.venv-benchmark/bin/python scripts/longform_tech/dry_run.py config/longform-tech/system-design-demo artifacts/system-design-demo
```

New in the Laravel video (Codex wrote arch/langs/bench/quote and the theme, then reviewed):
- `arch`: a whiteboard architecture diagram that draws itself. It has nodes, edges and groups, and a pulse travelling along a path. Boxes widen to fit their text.
- `langs`: the same task in one to four languages, side by side. It has a logo plus file bar and line-by-line typing, and the font size fits the pane.
- `bench`: animated benchmark bars with counting values and a source line.
- `quote`: a word-by-word quote with attribution. Mark paraphrases as such in `src`.
- `pointer`: a list where a red hand-drawn arrow glides to each item as it is spoken. Pair it with a `tick` sfx per item.
- `table` with `head`: any number of columns.
- spec `"theme": "blueprint"`: a navy drifting blueprint grid, Laravel red accent, taped whiteboard cards, and Caveat/JetBrains Mono (OFL, `assets/longform-tech/fonts`). The default `black` theme is unchanged.
- thumbnail `{"from","to","stamp"}`: logo-to-logos layout on the blueprint grid.

## Laravel video (`config/longform-tech/laravel`, 8 Dec 2026)
Script, spec, research (`research.md`, every number and quote sourced), 8 Codex boards, thumbnail and a free dry run (57 scenes, ~18 min, inspected) are done.
**VERIFIED 8 Dec 2026:** Chirp 3 HD (Charon) voice, 15:52, 1920x1080, 57 scenes in 16 chapters. QA PASS (-14.89 LUFS,
TP -2.19, duration matches the timeline). Frames inspected; the 8 scenes that sat 4-13 s on a bare heading now show their
upcoming items ghosted. In Generations as job `9436c12f…` with its Description & files package (dev
`docs/manual-imports-20261208-laravel.json`, `docs/generation-files/longform.json`). Unpublished.
The app's Google limit is now 5,000,000 characters a month, and Google failures stop the render (no local fallback).
A Kokoro version of the narration is kept only as an example: Media tools, Voice examples.

## What changed after the Laravel video (8-9 Dec 2026)
- **Resumable render:** `frames.render_frames_resumable` draws 2-minute pieces and keeps finished ones; a host restart or a crash
  costs one piece, not the whole video. Re-run the same command to continue.
- **Faint previews:** lists, tables, logo grids and whiteboard boxes show their upcoming items at 16% opacity until they are
  spoken, so no scene sits on a bare heading (8 scenes of the Laravel video had 4-13 s of that).
- **AI disclosure in the description:** `describe` adds the AI voice (Google Chirp 3 HD) and AI-made whiteboard art lines and the
  music credit; the same text is stored as the job's `credits` file.
- **Voice is Google only:** `--voice-engine kokoro` exists only for an explicit request; Google errors stop the render, no local fallback.
- **In Generations:** the video, thumbnail, description, credits, chapters, captions, research and style notes are in the
  **Description & files** dialog, with server paths and `scp` commands, see
  [generation-details.md](generation-details.md#copy-a-finished-video-to-your-laptop-scp-or-the-download-button).

![Description & files dialog](images/description-files-desktop.png)

Copy to the laptop: `scp ua:/home/uditaswal/docker/tubeforge/tubeforge-dev/data/artifacts/<job id>/final.mp4 .`
(identical bytes to the dashboard's Download video button).

## Rules learnt (keep)
- **Never an empty stage:** lists, tables, logo grids and whiteboard boxes show what is coming at 16% opacity until it is spoken.
- **Long renders are segmented** (`frames.render_frames_resumable`, 2-minute pieces): a host restart costs one piece.
- **Voice is Google only** for anything meant for upload; `--voice-engine kokoro` exists only for an explicit request.
- **Code panes:** JetBrains Mono ligatures turn `->` into arrows; the kit switches ligatures off for code.
- **Black background.** Whiteboard art sits on a white board card. Art prompts say "no text"; labels come from the kit, so they are always spelled right.
- **Product UIs:** never fake a vendor screenshot. Use a labelled HTML mock, or a real screenshot under a free licence with credit. Show the company logo when its name is spoken.
- **SFX:** modest and caused by something visible. At most one per scene, and the alert/sms motifs repeat only at the payoff.
  Long takes (shred 6.5 s) are trimmed in the mixer (`SFX_MAX_SECONDS`).
- **Music:** the operator picks it (they rejected all 15 library/Openverse candidates; the observability video uses their
  supplied City Lights by Snoozy Beats, CC BY 3.0, credit line in spec `music[].credit`, licence recorded as their statement).
  One track plays throughout unless a track lists `chapters`; with several tracks and no lists they rotate every 4 chapters.
  A short song is looped by `looped_track`: its fade-out is cut and seams get a 4 s equal-power crossfade (no level dip).
  The bed is carved under the voice by `media/mix.narration_mix` (about 20 dB below the voice).
- **Never reuse a preview's mix for the full video.** A stale `master.wav` once produced a 6-minute "full" final that passed
  QA; hence the always-remix rule and the duration gate. Mastering time now scales with length (`media/mastering.py`).
- **Spine:** voice/mix/master/finish come from `src/tubeforge/media/`; only the picture renderer is new.
- **No padding:** 34 min of real content beats 45 min of filler (operator: shorter is fine).
- **Always do a dry run before voicing.** The first dry run caught three things a paid render would have shipped:
  - item text overwritten by cue times (`t` collision, now `_t`);
  - overlapping flow boxes;
  - flow nodes not named aloud staying hidden while the pulse crossed them (the pulse now travels as each node is named);
  - images captured before they decoded (`ready()` now preloads every art/shot/logo file);
  - thin mock panels, colliding tail percentile labels and top-heavy logo grids (fixed in the kit).
- The quality gate reads the x264 CRF from the stream: mostly-black explainer frames encode at 2–3 Mbps at CRF 16, which is fine.
- Codex art from a shell: run with `< /dev/null` (the provider now also closes stdin). Otherwise `codex exec` waits on stdin until it times out.
- earshot's listening models (torch) are not installed on this host; measure the mix instead and ask the operator to listen.
- Process hygiene: one heavy job at a time; Chromium profiles go under `$TMPDIR`. Check `pgrep -af 'chromium|ffmpeg'` before stopping.

## Cost
- Chirp 3 HD: the whole script is ~27.9k characters (about US$0.84 at US$30/M before the free tier). With this month's earlier use (~38k) the full
  video exceeds the 60k `google_tts.monthly_char_cap`; the operator allowed raising it ("increase the google chirp limit as required").
  The preview (c00+c01) is ~3.3k characters.
- Codex: 13 single-image calls (10 first, then lone_server, two_roads, growing_bill) on the operator's plan (about 1–2 min each).

## Story mode: the running system map (10 Dec 2026)

Why and what was copied from which channel: [longform-reference-study.md](longform-reference-study.md).
A spec with a `story` key turns it on; videos without it render as before.

```json
"story": {
  "map": {"nodes": [{"id": "db", "t": "Database", "x": 76, "y": 40, "tone": "cy"}],
          "edges": [["app", "db"], ["guests", "app", "lb"]]},
  "chapters": {"c09": {"add": ["lb"], "ask": "Two servers now. Who sends each guest to which one?"},
               "c12": {"focus": ["db"], "ask": "The room is held, the payment fails. Now what?"}}
}
```
- Node `x`/`y` are percent of a 1700x620 canvas. A third value on an edge removes that wire once the named part appears.
- Each listed chapter opens for 3.4 s on the map: `add` parts light up and stay, `focus` parts are highlighted, `ask` is the question.
  `ask` is on screen only; it is not narrated. List every chapter except the cold open (a test checks the ids).
- Scene `@map {"h","sub"}` builds the whole system; `@map {"h","parts":[{"t","ids","at"}]}` lights one group per spoken cue.
- Also on in story mode: larger type, upcoming items at 34% (not yet bullets or steps), a typed first chat message, code panes sized to their longest line.
- Code: `rendering/tech/story_map.js` (shared with `thumb_map.html`), `longform_kit.html`.

## End screen (5 s)

Set `"end_screen": 5` in the spec (`true` also means the 5 s default, `DEFAULT_END_SCREEN_SECONDS`; values are clamped to YouTube's 5-20 s window;
`end_screen_headline` / `end_screen_sub` override the text). The align stage appends that silence after the narration (the music bed carries on)
and the timeline gets a final `endscreen` scene. Captions, chapters and narration timing are unchanged.

The card is drawn to YouTube Studio's editor on a 1920x1080 video (screenshot: `docs/images/youtube-studio-end-screen-editor.jpg`):

| Element | Position (x, y) | Size |
|---|---|---|
| Safe zone | 44-1876, 141-916 | 1832 x 775 |
| Video / playlist card (left) | 70-690, 430-779 | 620 x 349 |
| Subscribe circle (centre) | 810-1110, 455-755 | 300 x 300 (fixed by YouTube) |
| Video / playlist card (right) | 1230-1850, 430-779 | 620 x 349 |

The constants are `YT_*` in `pipeline/longform_tech.py`; `frames.audit_scenes()` fails the render if a slot leaves the safe zone, has another size,
comes within 24 px of another slot or covers the text. The end card does not drift or slide, and the audio dots are hidden on it.

After uploading, add the elements in YouTube Studio → Editor → End screen over the slots, keeping their default sizes (needs a video of at least
25 s; Shorts have no end screens).

An already rendered video:
- without an end card: `scripts/longform_tech/add_end_screen.py <spec folder> <work dir>`;
- with an older end card (for example the 10 s one): add `--replace`. Only the part from the last keyframe before the card is drawn again; the
  previous files are kept as `*-pre-replace.*`. The replaced file must be uploaded to YouTube as a new video: YouTube cannot swap a video's file.

## Correctness gate (11 Dec 2026)

The published-style system-design video had a booking example that double-booked, wrong arithmetic, shifted table headings and a
placeholder link. `make.py` refuses to continue on such faults for gated projects. New projects are gated by default; there is no skip flag. Four existing projects (dsa-day01, laravel, observability and system-design-demo) retain their prior workflow until proofs are added. They print a warning and their output is not gate-verified. Adding a proofs.py to one enables the gate for it.

| Gate | When | Rejects |
|---|---|---|
| content (`longform_verify.check_content`) | every run, so before paid voice and art | a code, table, chart, figure or safety-claim scene with no proof; a failed proof; a code proof that never ran the on-screen code; bad table columns or chat speakers |
| screen (`check_timed`, `frames.audit_scenes`) | before the frame render | table headings off their columns, wrong speaker labels, clipped or overlapping drawing, "in four minutes" said of a 72-second chapter |
| publish (`check_publish`) | before the description is written | placeholders; a link the voice promises that `youtube.links` (`[{"promise","url"}]`) does not provide |

Results are written to `<out>/gate-*.txt`.

**Proofs** live in `config/longform-tech/<video>/proofs.py`, keyed by a hash of the scene (screen content and narration), so an
edit makes the proof stale; the failure message prints the new hash. Rules:
- Code is executed as shown (`s.run(...)`). Code called safe is run with two callers at once, retries included.
- Numbers are recomputed from the narrated inputs, never copied from the screen.
- Outside facts use `s.sourced(...)`, which looks in the video's `research.md`.
- Only invented examples and plain advice may use `s.illustrative(reason)`; the count is printed so it cannot quietly grow.

**What it cannot catch:** a wrong idea with no code, number or trigger phrase; a source that does not say what the notes claim;
audio faults. So before a video is reported as ready, also read the narration once against each scene trying to disprove it, listen
to the voice where figures are spoken, and say what was not checked. The legacy projects have no proofs and must not be described as gate-verified until those proofs are added and checked.

## Fixing a mispronounced word (14 Dec 2026; automated 23 Dec 2026)
Chirp rejects `custom_pronunciations`, so change the spelling. Operator-approved: AI → "A I". English Chirp 3 HD (`GoogleTtsClient.synthesize_chirp(..., language_code="en-*")`) now automatically spaces common uppercase tech abbreviations (`AI` → `A I`, `DSA` → `D S A`, `API` → `A P I`, `CPU`, `GPU`, `LLM`, `SQL`, `CI`/`CD`, etc.) via `tubeforge.media.speech_text.prepare_chirp_english()` at TTS time so scripts, captions, and SRT stay clean. On an already-rendered video run `scripts/longform_tech/respell.py` (re-voices only chunks containing the word, stretches each to the old length, keeps the picture; `--borrow-chunk` splices a good take when a sentence-initial word keeps failing), then `make.py --stages audio,mux`. Originals are kept as `voice.before-<word>.wav` / `final.before-<word>.mp4`.

## Series themes, thumbnails & anti-demonetization standard (23 Dec 2026)
To avoid "Inauthentic / Repetitious Content" flags on YouTube and give each series its own visual identity:

| Series / Video Type | Visual Theme (`spec.json "theme"`) | Thumbnail Style | Companion GitHub Repo |
| --- | --- | --- | --- |
| **Daily DSA for the AI Era** (`docs/dsa-ai-era-series-plan.md`) | `constellations` (12 stars morphing Orion → Ursa Major → Cassiopeia → Cygnus → Lyra) | `style: "series"` (observatory dark + gold stars) | `cartpulse-dsa` (**CartPulse** — e-commerce engine) |
| **System Design for the AI Era** (`docs/system-design-ai-era-series-plan.md`) | `editorial-paper` (architecture deep dives) & `circuit-obsidian` (infra / internals) | `style: "series"` (warm daylight monograph or obsidian PCB) | `pulsepay-sysdesign` (**PulsePay** — distributed payments + AI fraud platform) |
| **Standalone tech deep dives** | `chalkboard-studio`, `blueprint`, or `motion` | Theme-matched `style: "series"` or custom diagram | Video-specific runnable examples |

Enforced automatically in `longform_verify.check_content()`:
1. **Visual variety:** Plain text cards (`@bullets`, `@steps`, `@compare`) must stay ≤ 35% of scenes and full videos (≥ 8 beats) must use at least 4 distinct scene kinds (`@curve`, `@array`, `@route`, `@arch`, `@code`/`@langs`, `@bench`/`@bars`/`@table`, `@term`, `@chat`, `@image`). Legacy scripts (`dsa-day01`, `system-design`) are exempt.
2. **Schema integrity:** `@table` must use `head` (not `cols`) when rendering >3 columns or column headers, and `@arch` nodes/edges must use `sub` and `{a, b}` dicts so data is never silently dropped.
3. **No cliché AI-slop phrasing** (`"in today's fast-paced world"`, `"let's dive in"`, `"game-changer"`, `"buckle up"`, etc.).
4. **No hyphenated tech acronyms in graphics** (`D-S-A`, `A-I`, `K-V` are rejected; write `DSA`, `AI`, `KV` normally).
5. **Runnable proof gate:** Every code/table/benchmark scene executes real code in `proofs.py` (self-contained so clean checkouts pass without external repo mounts).

Editorial & audio production standards (verified during render/review):
- **Episode length & first-principles depth:** For new teaching-quality episodes, target **5–7 core concepts in 20–30 minutes**, taught from first principles. Split or cut a topic that needs more concepts. Existing series plans and legacy episodes retain their original targets until revised.
- **Subtle BGM volume:** Long-form narration bed defaults to **`-28 dB` below voice** (`DEFAULT_BED_BELOW_VOICE_DB = 28.0`, validated finite `>= 0`, configurable via `spec.json "bed_below_voice_db"`) so music never competes with speech over 30–60 minutes.

### Opt-in teaching checks and blackboard work in progress

Set `"teaching_quality": true` in `spec.json` to add editorial checks for text-card share, timed reveals, sentence length, diagram node labels, and an intuition scene before code or tables in interior chapters. These checks do not replace the correctness proofs. `"theme": "blackboard"` selects the experimental black background and the existing Caveat display font. Neither option is enabled for legacy projects. Blackboard annotations are available as described below; the spatial HUD is not complete.

For both the System Design and DSA series, plan each new concept using this six-step ladder. Never skip the first three steps:

1. **Pain or question** (10–20 seconds): show one relatable problem.
2. **Plain mental model** (10 seconds): give one memorable, jargon-free sentence.
3. **Everyday analogy or tiny example** (45–90 seconds): walk through a few objects before showing code.
4. **Name and mechanics** (60–90 seconds): introduce the term and trace one operation visually.
5. **Break it** (45–60 seconds): show a failure or trade-off and the resulting decision.
6. **Compact code or real number** (optional, 30–45 seconds): demonstrate the intuition with a small example or measured comparison.

The opt-in gate rejects more than 20% combined `@pointer`, `@compare`, `@steps`, `@bullets` and `@table` scenes; a beat over 80 words without two spoken-word cues or two renderer-driven animation steps; diagram box labels over 10 words; paragraphs averaging over 22 words per sentence; and code or tables before an `@analogy`, `@toy`, `@scale`, `@spectrum` or `@trace` in an interior numbered chapter. These are mechanical checks, not proof that a ladder is well taught or that changes occur at a particular interval. Review the actual script and visuals as well.

For a data-driven `@curve`, pass `curves` as objects with `label`, `color` and normalized `values` arrays, plus `xLabel`, `yLabel` and optional `cursorFmt` containing `{value}` (percentage of the horizontal domain). An `@array` with `cells` takes optional `steps` with `at`, `highlight` cell indexes and `caption`; without `cells`, the legacy animation is retained.

Blackboard annotations are optional on any scene. `icons` is a list of `{ "name": "database", "x": 25, "y": 50, "at": "database" }` objects; positions are percentages of the scene, `size` is pixels, and `tone` may be `cy`, `grn`, `amb`, or `red`. Names: `person`, `crowd`, `laptop`, `browser`, `agent`, `neural-net`, `database`, `server`, `queue`, `coin`, `bell`, `doc`, `notepad`, `lock`, `cloud`, `arrow`, `check`, `cross`. Paths draw in order from the cue over `duration` seconds (default 0.8). `write` accepts `{ "text": "Name goes in", "x": 50, "y": 70, "at": "name", "duration": 1 }` and reveals characters over that interval. A `pointer` object accepts `x`, `y`, `dir` (`left`, `right`, `up`, `down`), `at`, and optional pixel `size`; it draws in coral at the cue. These overlays are shown only with `theme: blackboard`. Missing cues use the normal scene timing fallback.

For data-driven arrays, each step can override `cells`, `highlight`, `groups`, and `caption`; cell counts stay fixed for the scene. Groups have `label`, `cells` (zero-based indexes), and optional `tone`; their labels and indexes appear below the cells. The legacy animation remains the default when `cells` is absent. Custom curve values are normalized to the 0–1 chart height, linearly interpolated and clipped at the chart bounds; `cursorFmt` substitutes `{value}` with horizontal progress from 0 to 100. Review layouts and timing in a real render before delivery.

## Spatial chrome (opt-in)

Set `"hud": true` in `spec.json` to reserve space for chapter navigation, a 260px right rail and a bottom dock. Existing projects retain their original layout when the flag is absent. The chapter bar and beat dots come from the actual timeline; the end screen returns to full frame.

`hud_chapters` supplies chapter defaults keyed by chapter ID. Any beat can override either `rail` or `dock` in its scene parameters using `"hud"`. Each supplied field replaces that field; omitted fields persist into later beats and chapters. Use `"rail": null` or `"dock": []` to clear them. Changes occur at the beat boundary, not on a spoken-word cue. Keep labels short and limit items to fit the available space; the renderer clips overflow. Example:

```json
{"hud": true, "hud_chapters": {"c01": {"rail": {"mode": "numbers", "items": [{"label": "Requests", "value": "100/s"}]}, "dock": []}}}
```

```text
@arch {"nodes":[],"edges":[],"hud":{"rail":{"mode":"minimap","nodes":[{"id":"api","label":"API","x":50,"y":50}],"edges":[],"active":"api","decisions":[{"text":"Cache reads","done":true}]},"dock":[{"label":"Storage","choice":"memory"}]}}
Narration.

@title {"h":"Failure drill","hud":{"rail":{"mode":"log","items":[{"text":"Request sent","done":true},{"text":"Retry safely","done":false}]}}}
Narration.
```

Minimap coordinates are percentages (`0`–`100`); edges use `{"from":"id","to":"id"}`. `numbers`, `minimap` and `log` accept an optional `title`. Dock entries may also be short strings. The renderer takes per-beat snapshots so out-of-order frame capture preserves the same decisions and choices.

### Opt-in teaching scenes

Use these scene kinds explicitly in `script.lf`; existing projects retain their previous scenes. Each `at` must match a spoken word. Coordinates `x` and `y` are percentages of the scene; `w` and `h` are pixels. `tone` accepts the kit's `cy`, `red`, `grn`, `amb`, `mut`, and `blu` colors.

- `@sketch {"elements":[{"type":"icon","name":"server","x":30,"y":50,"at":"server"},{"type":"text","text":"API","x":30,"y":70,"at":"API"}]}`. Elements may be `icon` (a `ChalkIcons` name), `text`, `arrow`, `ellipse`, `cross`, or `check`; use `rotate` for arrows. `keep:true` retains all elements of the immediately preceding sketch in the same chapter. Each scene is independently seekable.
- `@evidence {"type":"bar","title":"Example","data":[{"label":"A","value":3}],"source":"Source","annotations":[{"type":"circle","x":50,"y":50,"at":"example"}]}`. Types are `bar`, `line`, `quote`, and `terminal`; the latter two use `text` instead of `data`. Annotations are `circle`, `underline`, `vline`, `callout` (with `text`), or `arrow`; `tone:"grn"` makes markers green. A source line and a correctness proof are required.
- `@scorecard {"rows":["A","B"],"criteria":["Fast"],"stamps":[{"row":0,"col":0,"value":"pass","at":"fast"}]}`. Row and column indices start at zero; values are `pass`, `fail`, or `neutral`. Repeat earlier stamps in a later scorecard to show the accumulated matrix. A correctness proof is required.
- `@trace {"lines":["save()","reply()"],"steps":[{"line":0,"state":["saved"],"at":"save"}],"fail":{"at":"lost","target":"reply","label":"lost"}}`. Each step replaces the displayed state and highlights a zero-based line; `fail` is optional. A correctness proof is required; executable code shown still needs an appropriate proof of its behavior.

These scene types are **IMPLEMENTED**, pending reviewer-run tests and real-frame inspection. The renderer is deterministic when seeking; no browser, render, or paid provider was run as part of this change.

Additional opt-in concept scenes (all `at` cues refer to spoken words):

- `@analogy {"object":"Phone contacts","mappings":[{"everyday":"Name","technical":"Domain","at":"name"}]}` maps an everyday object to up to four ideas.
- `@toy {"mode":"lane","lanes":[{"label":"First","item":"Car","at":"first","duration":2}]}` moves labeled items along lanes. `mode:"buckets"` uses `buckets:["A","B"]` and `items:[{"label":"Smith","bucket":0,"at":"Smith"}]`; items accumulate in zero-based buckets. `mode:"balance"` uses `steps:[{"state":"Balance: 100","outcome":"Ready","at":"ready"}]`, optionally with `tone:"red"` for a bad outcome.
- `@scale {"items":[{"label":"Small","value":1},{"label":"Large","value":16}]}` compares square areas using positive values in the same units. The labels must supply the units when relevant.
- `@formula {"terms":[{"text":"total","tone":"cy","at":"total"},{"text":"="},{"text":"base","tone":"grn","at":"base"}]}` reveals equation terms in order.
- `@spectrum {"left":"Flexible","right":"Strict","markers":[{"label":"Example","position":35,"at":"example"}]}` places markers on a 0–100 continuum.
- `@chaos {"nodes":["Client","Service"],"steps":[{"node":0,"label":"Request","at":"request"},{"node":1,"label":"Down","fail":true,"at":"down"}]}` highlights a request path and failure steps. Node indices start at zero.

These concept scenes require correctness proofs for production, including illustrative-example proofs where appropriate. The illustrative `demo-blackboard` project exercises every teaching scene, including all toy modes. To produce its free, silent stills and contact sheet locally (no voice, image generation, or external calls):

```bash
PYTHONPATH=src scripts/with_disk_tmp.sh .venv-benchmark/bin/python scripts/longform_tech/dry_run.py config/longform-tech/demo-blackboard data/longform-tech/demo-blackboard-dry-run
```

The demo is a visual sampler, not a production script or a correctness-gated episode. Its stills and motion require reviewer inspection before claiming **VERIFIED**.
