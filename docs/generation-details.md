# Generations: "Description & files" panel and the style ledger

Every finished video in **Generations** has a **Description & files** button. It opens one dialog with:

| Section | Artifact name | Notes |
|---|---|---|
| Description (Copy button) | `description` | Also stored as the job's `video_description`, so publishing drafts pick it up |
| Credits (Copy button) | `credits` | Music licence lines (CC BY needs the exact credit), effects, AI voice/pictures disclosure |
| Thumbnail | `thumbnail` | View, download, server path, scp |
| Final video | `final` | Server path and scp command (Copy buttons) |
| Audio: voice + music / voice only | `audio_mix`, `audio_voice` | Players plus download; WAV is converted to 192 kb/s MP3 when attached |
| Captions (SRT) | `captions` | Only real spoken captions. An `.ass` overlay file is not captions |
| Timestamps / chapters | `chapters` | Taken from the description's chapter block when not given |
| Timed script | `transcript` | The script the narration was read from |
| Research before the video | `research` | The research notes / sources read before writing |
| Template & editing style | `style_notes` | See the style ledger below |
| Style screenshots, AI storyboard, contact sheet | `style_frames`, `storyboard_ai`, `storyboard` | Images, open full size |

The panel says which items are not attached yet. API: `GET /api/jobs/{id}/details`. Code: `src/tubeforge/reference/generation_extras.py`
(attach + details), `src/tubeforge/reference/video_package.py` (frames, SRT, thumbnail, style notes), UI in `api/app.py` (`openDetails`).

## Make and attach a package (scripts, no AI call)

```bash
cd /home/uditaswal/docker/tubeforge/tubeforge-dev; P=../Youtube_Video_Producer/.venv-benchmark/bin/python
# Series episode (Hinglish description from the episode's own captions; finish_episode.py runs this for new episodes)
PYTHONPATH=src $P -m scripts.series.package_episode data/series/mahabharata/ep10 --job <job prefix> \
    --final data/artifacts/<job>/final.mp4 --manifest docs/generation-files/mahabharata.json
# Any long-form video (documentary, tech explainer): see the flags in the script's docstring
PYTHONPATH=src $P scripts/package_video.py --job <job> --final ... --out <dir>/package --slug <slug> \
    --style docs/generation-files/styles/<slug>.json --description ... --manifest docs/generation-files/longform.json
# Attach (backs up the DB first; re-running is safe)
PYTHONPATH=src $P scripts/attach_generation_files.py docs/generation-files/<manifest>.json --dry-run
PYTHONPATH=src $P scripts/attach_generation_files.py docs/generation-files/<manifest>.json
```

A video not yet in Generations is imported first with `scripts/import_videos.py` (docs/importing-videos.md).
The dashboard reads the database per request: no restart needed for new attachments.

### Descriptions
- Bharat (Hindi) series: Hinglish (Roman) text built from the episode's Roman captions: hook, "Is bhaag mein", the cliffhanger,
  source (Ganguli translation, Project Gutenberg link), music credits, AI voice/picture disclosure, hashtags (character names found in captions).
- Long-form: the pipeline's own `description.txt` (tech long-form: `make.py --stages describe`; documentaries: `docu_make.py`).
- Never promise an upload schedule ("Agla bhaag jald", not "kal").

## Style ledger: avoid templated, repetitive videos

YouTube's monetisation policy does not reward templated or repetitive content. `docs/style-ledger.md` has one row per video
(template, signature look, frame strip); `data/style-ledger/<slug>/frames.jpg` holds six frames; each video's `style_notes`
says what it looked like and what to do differently next time.

**Before planning a new video:** read the last rows of the ledger and open the frames of the last 2-3 videos of the same channel;
choose a template/look that differs, and record in the new video's style JSON what changed. No need to re-watch old videos.

Current state (8 Dec 2026): all nine Mahabharat Katha parts share one look (painted stills + parallax, Roman captions, MacLeod bed),
and both Hindi documentaries share another (Ravi Varma-style stills + Ken Burns). The next videos in each line should change format.
