# Generations: "Description & files" panel and the style ledger

Every finished video in **Generations** has a **Description & files** button. It opens one dialog with:

| Section | Artifact name | Notes |
|---|---|---|
| Description (Copy button) | `description` | Also stored as the job's `video_description`, so publishing drafts pick it up |
| Companion article (Markdown) | `website_article` | Independent ProtoTech website article (`article.md`) with Copy, Download Markdown, and Download original file controls (`docs/prototech-website-content.md`) |
| Website content bundle (JSON) | `website_bundle` | Bundle metadata (`bundle.json`: article URL, lab IDs, quiz ID, course manifest status, contract status) |
| Tags (Copy tags) | `tags` | Attach `tags.txt` with comma- or newline-separated tags. Copies one line for YouTube Studio, keeps tags in order up to 500 characters, and reports omissions. |
| Credits (Copy button) | `credits` | Music licence lines (CC BY needs the exact credit), effects, AI voice/pictures disclosure |
| Thumbnail | `thumbnail` | View, download, server path, scp |
| Final video | `final` | Server path and scp command (Copy buttons) |
| Audio: voice + music / voice only | `audio_mix`, `audio_voice` | Players plus download; WAV is converted to 192 kb/s MP3 when attached |
| Captions (SRT) | `captions` | Spoken captions for upload |
| Timestamps / chapters | `chapters` | Taken from the description's chapter block when not given |
| Timed script | `transcript` | The script the narration was read from |
| Research before the video | `research` | The research notes / sources read before writing |
| Study notes (ZIP) | `notes` | Downloadable bundle of Markdown chapters and runnable examples |
| Template & editing style | `style_notes` | See the style ledger below |
| Style screenshots, AI storyboard, contact sheet | `style_frames`, `storyboard_ai`, `storyboard` | Images, open full size |

The panel says which items are not attached yet. API: `GET /api/jobs/{id}/details`. Code: `src/tubeforge/reference/generation_extras.py`
(attach + details), `src/tubeforge/reference/video_package.py` (frames, SRT, thumbnail, style notes), UI in `api/app.py` (`openDetails`).

## Copy a finished video to your laptop (scp or the Download button)

![Generations list: Watch video, Download video, Description & files](images/generations-laravel-desktop.png)

Open **Description & files**; the **Final video** card shows the server path and a ready `scp` command with **Copy path** and
**Copy scp command** buttons (the thumbnail card has its own):

![Final video card with path and scp command](images/scp-final-video-desktop.png)

On a phone-width screen the same cards stack:

![Description & files at 390 px](images/scp-final-video-mobile.png)

```bash
# run on the laptop, from the folder where the file should land ("ua" is the SSH host alias)
scp ua:/home/uditaswal/docker/tubeforge/tubeforge-dev/data/artifacts/<job id>/final.mp4 .
rsync -P ua:/home/uditaswal/docker/tubeforge/tubeforge-dev/data/artifacts/<job id>/final.mp4 .   # same file; resumes after a dropped connection
sha256sum final.mp4        # compare with the line in <job id>/SHA256SUMS on the server, when the folder has one
```

**Is there a quality difference between `scp` and the dashboard's Download video button? No.** Both send the same bytes.
`GET /api/jobs/{id}/artifacts/final?download=1` is a plain file response (`FileResponse`): nothing is re-encoded, resized or
compressed, and it only changes the file name to `<job prefix>-final.mp4`. `scp` copies the file as it is on disk. Check the file
you copy, not the route: the "Observability" final (439,201,990 bytes, 1920x1080 H.264 about 1.8 Mb/s, AAC 208 kb/s, 29:15) matches its
`SHA256SUMS` on the server (`sha256sum -c`, 9 Dec), and a copy that matches that line is the original.

What does differ is only convenience and risk:
- `scp` and `rsync -P` do not time out and need no browser memory; the browser Download button goes through the SSH tunnel on
  port 62065 and can stop on a long file (resume is not guaranteed). Use `scp` or `rsync -P` for files over about 200 MB.
- **Watch video** in the dashboard plays the same file, but the browser may pick a lower buffer or hardware decode. Judge quality
  from the downloaded file in a desktop player, never from the dashboard player.
- Upload the copied `final.mp4` itself. Do not upload a re-saved or screen-recorded copy; YouTube re-encodes on its side
  regardless, and the best input is the original file.
- Copy the other files the same way: `thumbnail.png`, `captions.srt`, `description.txt`, `chapters.txt`, `credits.txt`
  (all listed with their own scp command in the panel).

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

### Attach the system design study notes

Run `python3 scripts/system_design/pack_notes.py data/system-design-notes.zip` from the study notes worktree.
The archive opens at `00-start-here.md` and keeps the relative chapter and `code/` links intact. The packer
includes the chapter Markdown files and Python examples in sorted order with fixed ZIP metadata.

From the dashboard checkout, use the attachment commands above with a manifest like this, substituting the
finished generation's job ID and the absolute path to the ZIP.

```json
{"jobs": [{"job_id": "your_job_id", "files": {"notes": "/path/to/system-design-notes.zip"}}]}
```

After attaching, open **Generations → Description & files → Download Study notes (ZIP)**.

### Documentary captions

Run `PYTHONPATH=src python scripts/docu_captions_srt.py DOCU_DIR [--model-dir LOCAL_WHISPER_SNAPSHOT]` to write UTF-8 `captions.srt`. It converts spoken `Caption` events from ASS with their original timestamps. For a documentary without those events, it uses the narration in `plan.json`, the scene windows in `timeline.json`, and, when a local model is supplied, forced alignment against `voice.wav`. The Ramayan alignment trial crossed the host memory-pressure limit, so both Hindi documentaries use character-proportional estimates within each scene's narration window. Copy the SRT into `package/` and list it under `captions` in the manifest.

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


## Files added in December
| Kind (panel label) | What it holds |
|---|---|
| `quizzes` (YouTube quizzes) | Quiz drafts timed from the narration (question, answers, correct one, explanation, source), to type into Studio by hand. `docs/youtube-quizzes-research.md` |
| `carousel_captions` | Captions for YouTube Posts, X, Instagram, Threads and Facebook, within each platform's limit. `docs/carousel.md` |
| `carousel_preview` | Contact sheet of the 4:5 slides; the full decks (4:5, 1:1, X four-card) are in `data/carousels/<slug>/` as a zip |
| `tags` | Comma-separated, de-duplicated, 500-character YouTube tags with a Copy tags button |
Captions drafted by `scripts/captions_from_audio.py` are machine transcripts or approved text with estimated timing: proof-read before uploading.

Markdown shown in generation details, plans, saved briefs and plan editors has Copy and Download controls. Copy reports clipboard errors; Download saves the displayed text as a Markdown file; use Download original file for the full attached file in its original format.
