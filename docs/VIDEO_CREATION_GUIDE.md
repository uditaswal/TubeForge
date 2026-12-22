# TubeForge Video Creation Guide (CLI & Dashboard)

This is the single reference for **both human operators and AI agents** to create, validate, render, QA, and import videos without being forced to use the web dashboard — while using the **exact same production spine** (`tubeforge.media`, `pipeline/registry.py`, `scripts/series/`).

---

## 1. Choose Your Entry Point (Same Spine Underneath)

| Path | Best for | Command / Entry |
| --- | --- | --- |
| **Unified Video CLI** | AI agents & scriptable episode production (Mahabharata / series Shorts, hybrid Veo + stills, editorial overlays) | `PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py <cmd>` (or `python -m tubeforge.cli video <cmd>`) |
| **Dashboard API CLI** | Submitting a Story/Reference Short brief to the Docker worker queue | `PYTHONPATH=src .venv-benchmark/bin/python -m tubeforge.cli create-video --title "..." --note "..."` |
| **Creator Studio Web UI** | Interactive review, Day review, Clips selection, Publishing drafts | `http://127.0.0.1:62065` (loopback; SSH tunnel if remote) |

All three paths share `src/tubeforge/media/` (voice, Whisper word timing, mix, two-pass mastering to −15..−13 LUFS / ≤ −1.5 dBTP, finish) and `src/tubeforge/pipeline/registry.py`.

---

## 2. End-to-End CLI Workflow (Zero Repeated Token Waste)

Run all commands from the repository root with `PYTHONPATH=src .venv-benchmark/bin/python` (and `TMPDIR=$HOME/tmp` or `scripts/with_disk_tmp.sh` on low-RAM `/tmp` hosts).
*Packaging boundary:* `tubeforge video scaffold` and `tubeforge video qa` are fully packaged in `src/tubeforge/video_cli.py` and work from an installed wheel anywhere; `validate` and `render` invoke `scripts/series/` and require running inside a TubeForge repository checkout.

### Step 1 — Scaffold a new episode (zero boilerplate)
```bash
PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py scaffold \
  mahabharata 11 \
  --title "सत्यवती का रहस्य" \
  --source "Ganguli Adi Parva, Sambhava Parva, Sec. CV (105)" \
  --out data/series/mahabharata/ep11
```
This creates `episode.json`, `stills/`, and `clips/` pre-populated with safe defaults, licensed music slots, editorial overlay examples, and per-line `voice_directions`.

### Step 2 — Edit `episode.json` for high-craft, anti-slop quality
To ensure videos never look like repetitive AI slideshows (YouTube inauthentic/repetitious content risk):
1. **Character continuity & reference sheets (`config/mahabharata-art-style.json`):**
   - Use setting-appropriate character tokens (`{satyavati_queen}` inside palace/courtyard scenes; `{satyavati}` only in river/fisherwoman scenes).
   - Store canonical character portraits in `data/series/mahabharata/characters/<token>.png` (for Imagen / Nano Banana / Whisk / Veo consistency).
2. **Hybrid Motion (Veo / Flow hero micro-clips + stills):**
   - Generate 2–3 short 3–5 s image-to-video clips from your approved keyframe stills in Google Flow (Veo Fast/Lite ≈ 10–20 credits/clip out of your 1,000 monthly Google AI Pro credits).
   - Drop them in `ep11/clips/s2.mp4` and add `"video_clip": "clips/s2.mp4"` on that still in `episode.json`. `make_video.py` automatically scales/crops to 1080×1920 @ 30 fps and splices them seamlessly with depth-parallax stills.
3. **Editorial / educational overlays (`overlays` in `episode.json`):**
   - Add 2–3 data-driven teaching overlays (`citation`, `term_card`, `lineage`, `callout`) synced to line indices. They render in the upper safe band (`y=225..345`) without colliding with captions:
     ```json
     "overlays": [
       {"line": 0, "kind": "citation", "title": "ADI PARVA · SEC. 105", "subtitle": "Ganguli translation"},
       {"line": 3, "kind": "term_card", "title": "NIYOGA", "subtitle": "Vedic succession custom"}
     ]
     ```
4. **Beat-directed voice performance (`voice_directions` in `episode.json`):**
   - Control pacing and tone per line (`style`, `rate`, `pause_after_s`). Works with `--provider gemini` (Gemini TTS style prompts via `google_tts.py`), `--provider chirp` (Chirp 3 HD rate + pauses), `--provider kokoro` (local free Hindi), or `--provider synthetic` (offline zero-cost smoke test).

### Step 3 — Validate before spending any API credits or render time
```bash
PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py validate \
  data/series/mahabharata/ep11 --strict-continuity
```
Checks in one command: JSON schema, caption line limits (≤24 chars/line), character token validity, **setting-vs-prop continuity rules** (e.g., blocks boat oar in palace), character reference sheet availability, still/video_clip file readiness, and anti-slop warnings.

### Step 4 — Plan and render (30 fps video, 48 kHz stereo AAC audio)
```bash
# Dry-run plan (executes nothing)
PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py render \
  data/series/mahabharata/ep11 --plan

# Paid Google voice + Codex stills require explicit operator approval and budgets:
PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py render \
  data/series/mahabharata/ep11 --provider chirp --fps 30 --max-chars 900 --max-images 7 --finish

# Offline / zero-cost local test render:
PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py render \
  data/series/mahabharata/ep11 --provider kokoro --fps 30 --classic
```

### Step 5 — One-command technical QA + contact sheet
```bash
PYTHONPATH=src .venv-benchmark/bin/python scripts/video_cli.py qa \
  data/series/mahabharata/ep11/final.mp4
```
Replaces 5 manual FFmpeg commands in one call: probes resolution (`1080x1920`), fps (`30`), duration (`25–120 s`), audio spec (`aac 48000Hz 2ch`), loudness (`-15..-13 LUFS`, `<= -1.5 dBTP`), black/freeze/silence anomalies, and generates a 6×2 contact sheet (`qa/contact_audit.png`). **Always open and visually inspect the contact sheet PNG and listen to the final mix before approving.**

### Step 6 — Import into the Dashboard (Generations) with a clean cover
```bash
PYTHONPATH=src .venv-benchmark/bin/python -m scripts.series.make_import_manifest \
  data/series/mahabharata 11 --out docs/manual-imports-ep11.json
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py docs/manual-imports-ep11.json --dry-run
PYTHONPATH=src .venv-benchmark/bin/python scripts/import_videos.py docs/manual-imports-ep11.json
```
`make_import_manifest.py` automatically attaches `cover_file` (`thumb_1080x1920.jpg`, caption-free) and `timeline_file` (`work/timeline.json`) so Generations never shows a subtitled mid-sentence frame as the cover.

---

## 3. Skills Registry Quick Reference

- **`.agents/skills/` (18 skills, auto-loaded by Antigravity, Codex, and Claude):**
  - *Hashed production prompt resources* (`src/tubeforge/providers/content/youtube_skills.py`): `yt-script`, `yt-package`, `yt-seo`, `om-short-production`, `om-storyboard`. Editing these changes prompt SHA-256 hashes and requires runner sync.
  - *Unhashed review & planning skills* (safe to use/update freely): `om-video-quality` (includes `qa_check.py`), `om-social-delivery`, `om-thumbnail-craft`, `viral-short-form`, `bang-motion`, `yt-audit`, `yt-chapters`, `yt-comment`, `yt-edit`, `yt-plan`, `yt-retention`, `yt-shorts`, `yt-viral`.
- **`.claude/skills/faceless-shorts/`:** Code-rendered Shorts skill (6 styles). Only use its **2D** styles (`inside-out`, `stick-story`, `paper-atlas`) on this 3.7 GiB RAM host; never run 3D/software-GL renders here.

---

## 4. Token-Saving Helper Scripts

| Script | What it replaces |
| --- | --- |
| `scripts/video_cli.py scaffold\|validate\|render\|qa` | Boilerplate JSON writing, continuity checks, multi-step FFmpeg QA probes, contact sheet generation |
| `scripts/series/finish_episode.py` | Music2 mix + 48 kHz mux + package + QA in one command |
| `scripts/series/make_import_manifest.py` + `scripts/import_videos.py` | Manual DB/bundle registration into Generations with clean `cover_file` |
| `scripts/cleanup_backups.py` | Dry-run-by-default cleanup of loose `data/tubeforge.db.bak-*` files into `data/backups/` |
