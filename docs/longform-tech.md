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
`chapters.txt`, `description.txt` + `tags.txt` (from spec `youtube`, `music[].credit` and `description_extra`), `final.mp4`, `qa.json`.
The frames stage reuses `video.mp4` only when it is newer than `timeline.json`; the audio stage always remixes when listed.
QA fails a final whose length differs from the timeline by more than 1 s.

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

## End screen (10 s)

Set `"end_screen": 10` in the spec (clamped to YouTube's 5-20 s window; `end_screen_headline` / `end_screen_sub` override the text). The align stage
appends that many seconds of silence after the narration (the music bed carries on) and the timeline gets a final `endscreen` scene: a headline plus
empty slots for two recommended videos and a round subscribe slot. The captions, chapters and narration timing are unchanged, and the total length grows
by the tail. After uploading, add the elements in YouTube Studio → Editor → End screen over the slots (needs a video of at least 25 s; Shorts have no end screens).
Already-rendered videos are not changed: re-run the `align`, `frames`, `audio` and `mux` stages to add it (the voice is cached, so it is free of paid calls).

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
- **Episode length & first-principles depth:** Full course episodes target **30–60 minutes** (~4,500–8,000 spoken words). Explain every term from first principles with an analogy, an animated visualizer (`@curve`, `@array`, `@route`) or custom illustration (`@image`), and runnable code.
- **Subtle BGM volume:** Long-form narration bed defaults to **`-28 dB` below voice** (`DEFAULT_BED_BELOW_VOICE_DB = 28.0`, validated finite `>= 0`, configurable via `spec.json "bed_below_voice_db"`) so music never competes with speech over 30–60 minutes.
