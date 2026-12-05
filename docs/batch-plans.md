# Batch plans (script-batch production)

Operator notes for importing a plan file, producing a day of Shorts, reviewing, staging exports and the overnight schedule. Example plan: `examples/batch-plan-example.md`.

## Batch plan import

In signed-in Studio, open **Batch plans**. Choose a markdown file (or paste it),
select **Validate and preview**, review the table and any line-numbered errors,
then **Commit import**. Each `## Heading` requires exactly one fenced `yaml`
block with `id`, `title`, `concept`, and `beats: [{t: 0, point: Hook}]`.
Optional fields include `length_s` (30–90; default 60), `ending` (`loop` or
`debate`), `channel`, `publish_at`, `hook`, `cta`, `claims_to_verify`, `sources`,
`thumbnail: {text: ..., visual: ...}`, `tags`, and opaque `narration` text.
The **Video profile** selector or a per-short `profile: kahani` field can preserve a Kahani choice in the plan. Kahani rows can be selected for production after the updated worker image and local multilingual model are installed. The worker checks its dependencies before a writer call. The **Kahani voice** selector sets `hf_alpha` or `hf_beta` for Kahani shorts in the import; a per-short `voice_id` takes precedence, and the default is `hf_beta`. Changing the selector requires validating the import again. Kahani requests target 30–60 seconds; in exact mode the full supplied narration is preserved, and a script that cannot fit must be revised rather than shortened automatically. A per-short `profile: standard` overrides the import selector. Existing plans with no profile continue to use the standard workflow.

**Illustrated Cuts (`profile: illustrated`).** A short may set `style_preset: <id>` (from `config/style-presets.json`, e.g. `mahabharat-epic`) and `audio_preset: <id>` (from `config/audio-presets.json`); naming an Illustrated Cuts style preset selects the profile. The import form also accepts a plan-level default `style_preset`/`audio_preset` for shorts that set none (story/standard presets change nothing). An unknown id is a line-numbered import error that lists the known ids. The job is a normal Hindi short: the writer plan (prompt `m6-content-illustrated-v1`) goes to script approval, then the local producer (`pipeline/illustrated_local.py`: Kokoro, FFmpeg and the sound-effect pack; no Whisper, no HyperFrames) renders it and the final goes to Day review and staging like a Kahani. Pictures come from `data/illustrated-stills/<job id>/` when `sceneNN.png` files exist there, otherwise from the Codex image provider capped by Settings `illustrated.max_images`. Length is 30-90 s. AI script revision is not available for these jobs yet.

**Pictures for Illustrated Cuts ("waiting for pictures").** The worker container has no `codex`, so it cannot draw. When a job reaches rendering and `data/illustrated-stills/<job id>/` has fewer than one picture (`sceneNN.png`, over 1 KB) per scene, the job is not failed: it records a `stills_pending` event (needed and ready counts), is released and looked at again about every 60 s, and shows as waiting for pictures. This never counts against a retry limit or the script allowance, and it renders by itself once the pictures exist. To make them, on the host: (1) `python scripts/illustrated_stills.py --list` shows the jobs whose script is approved and how many images each still needs; (2) the operator approves a budget with `python scripts/illustrated_stills.py --approve-images N` (the only way the approved count rises; it is kept in `data/illustrated-stills/budget.json` as `{"approved_images": N, "used": M}`; with no budget it draws nothing and prints the number it would need); an assistant may run these only on the operator's request, stating the image count first; (3) `nice -n 10 python scripts/illustrated_stills.py --run [--job <id>]` draws the missing pictures one at a time through the Codex image provider, never beyond the budget, recording usage after each image; it skips files that exist, so it can be repeated. `pipeline.illustrated_local.stills_status(stills_root, job_id, scene_count)` gives `{"needed", "ready"}` for the queue view. Plans with more scenes than Settings `illustrated.max_images` still stop with a message when codex is available in the process.

**Automatic input repair.** `pipeline/input_repair.py` fixes small mistakes deterministically and reports each as a visible import note instead of rejecting the plan: stray spaces and casing in `profile`/preset ids, invisible characters in titles, unknown fields dropped, a missing id made from the title, `length_s` clamped, and (for an Illustrated plan) caption lines re-wrapped at word boundaries with characters that break the ffmpeg text filter removed. A structural error (nothing readable, an unknown preset id) still fails with its line number.

Publish dates are metadata; importing never schedules or uploads anything.

**Your own script.** Add `script: |` (or `narration: |`, the same field; giving both is an error) to the short's yaml block. `narration` is used: the writer keeps your wording and order, splits it
into 8–15-word scenes (blank lines mark your scene breaks), and only trims, fixes spoken-form
symbols or fills gaps from the cited sources. It still passes the hook/craft gates and the script
review, where you can edit every section. Studio's New generation form has the same optional
"Your own script" box. Import preview and the boxes show a live fit meter (words, estimated
seconds, aim range, what to cut or add), from `POST /api/script-fit`. **Copy markdown format** and
**Copy AI script guide** (30/45/60/75/90 s) give the plan template and a brief to paste into
another AI agent (`GET /api/script-guide?kind=format|guide&length_s=`).

**Kahani audio.** Every Kahani short uses the reel delivery by default (tight timing, drone bed, quiet licensed sound effects on the story's beats, closing silence and boom). Add `audio_delivery: standard` in a short's yaml block to turn the sound effects and reel pacing off for that short, or `audio_delivery: reel` to ask for it explicitly; leave it out to follow Settings (Kahani Shorts, "Default audio for Kahani Shorts", on by default). The same choice is the **Audio style** list in Studio's New generation form (first option, "My default", follows Settings). It applies to Kahani only: a Story short ignores it.

**Kahani narrator.** `voice_source: local` (the free Kokoro voice) or `voice_source: google` (paid; needs `GOOGLE_TTS_API_KEY`) in a short's yaml block chooses the narrator for that short; leave it out to follow Settings ("Use the Google voice for kahani Shorts", off by default). `google_voice: Algenib` (any of the 30 Gemini voice names; the list is in Settings and `docs/google-voice.md`) picks the Google voice for that short, otherwise the voice saved in Settings is used. A short that asks for `google` while no key is set fails with the reason instead of sounding like Kokoro. Leaving both fields out does not change an existing short's identity. Leaving the field out does not change an existing short's identity.

**Exact script (word for word).** Add `script_mode: exact` next to `script:` in the yaml block (or tick "Use my script exactly" in Studio's New generation form, or turn on "Use every script I provide word for word" in Settings). The writer then only plans the scenes, headings, diagrams and sources around your text: your wording is forced back in after it answers, so nothing can change a word, and the hook, craft, number and title checks and the rewriting passes are skipped. Structure, layout, the length cap and claim/source binding still apply, the claims are marked for review, and you vouch for the facts. Fitting happens around your wording, never through it: scenes are re-cut to the 8-15 spoken words the layout needs (cut at your own breaks and sentence ends where possible, at clause breaks otherwise; where a cut falls inside a sentence a full stop is added there, because every scene must end in sentence punctuation. Punctuation only, never a word, and the notes say how many); the video length follows the script when the requested length does not fit (30-90 s); only when the script is longer than a 90 s video allows are whole lower-value sentences dropped (never the first or last; figures and names are kept longest). Every adaptation, and every dropped sentence verbatim, is listed in the length meter, the import preview and the job's Activity (`script_fitted`). Two things to keep in mind when writing an exact script: every scene between the first and the last must state a checkable fact from your sources, so a pure transition line ("Here is what each one does") has nothing to cite and is rejected, fold it into the hook or the next scene; and the scene count is the number of blocks (the writer is told so even above the 16-19 profile range). A closing follow or comment ask is kept as you wrote it, and its call-to-action headline is taken from those words. Either writer works; the Codex host runner must be the updated one, and an older one is refused with a clear message before any attempt is used. `assist` (the default) keeps the old behaviour: the writer fits and checks your script.

**Pronunciation.** All-caps acronyms are spelled by letter; words said as words must be listed.
Built in: README, JSON, YAML, GUI, TODO, FIXME, and any 5–6-letter capitals with a pronounceable
shape. Add your own with `pronunciation_lexicon` in the pacing config (`readme: "read me"`, or
`nasa: nasa` to keep a word as is). Changing these rules re-synthesises narration (profile hash).
Re-importing skips identical IDs, updates unused shorts, and reports conflicts
for changed shorts already reserved or produced. A validation error saves nothing.

Filter Batch plans by day, select shorts, then choose **Produce selected shorts**.
A configured vertical preset must support every selected duration. Each short
becomes one normal generation; repeat clicks reuse its existing job. Script and
preview approvals remain in Generations. The queue waits for these approvals,
uses the existing heavy-work lease, and records checker results in Activity.
A failed or cancelled short does not block later work; exhausted script allowances
require an operator decision. Finished batch jobs stop before publication.
Progress uses measured completed work; ETA stays unavailable before timing evidence
or while approvals are pending. No script attempt allowance is reset.

Open **Batch plans → Day review queue** to inspect a day's final videos, available
thumbnails, QA output, and script/beats. **Approve** binds the exact video and
review identity; **Stage as ready** requires that approval and matching successful
QA. Ready is local staging only. **Reject** returns the item to needs review.
**Regenerate** creates a new ordinary generation with fresh script/preview/final
review requirements; it preserves the exact brief and its script allowance.
An unchanged script may replay its accepted cache. Existing decisions are invalid
if reviewed artifacts change. Missing thumbnails and unfinished videos are shown
truthfully; the player stays open during background refresh.

Batch finals also receive a local 1080×1920 portrait thumbnail using the existing
thumbnail composer. Plan `thumbnail.text` takes precedence over the generated
package's first nonblank thumbnail option. The visual hint is advisory; no image
is fetched. A thumbnail failure leaves the video intact and appears as a truthful
unavailable reason in Day review. Worker restart resumes missing thumbnail work.

## Overnight batch production

Apply the current database migrations before starting updated web, scheduler and
worker processes (`alembic upgrade head`). On Batch plans, use a **Plan ID**
(default `default`) when importing a file. Short IDs remain globally unique;
importing an existing ID under a different plan reports a conflict.

**Produce automatically** is off by default. Save a local start time, IANA time
zone (default Asia/Kolkata), and target day offset (`1` produces tomorrow's dated
shorts tonight). The existing scheduler submits ordinary manual-review jobs;
no approvals or staging happen automatically. Next run and last submission result
are shown in Studio. “Done” means submission finished, not that videos passed review.
Interrupted submissions resume the same short IDs after their five-minute lease;
repeated fires reuse existing jobs and preserve script allowances.

**Hold all batch production** prevents manual/automatic batch creation,
regeneration, and new batch worker admission across every plan. Running work
stops at its next ownership/checkpoint check; the current operation may finish.
Turn hold off to resume. Hold does not affect unrelated non-batch jobs or approve,
stage, upload, or publish anything.

## Local staged exports

**Stage as ready** now writes the final video, registered portrait thumbnail,
and `package.json` under the existing publishing staging area:
`data/publishing/staging/batch/<plan-id>/<date>/<short-id>/` (relative to the
configured artifact root's parent). The date is the short's publish metadata date,
or the review date in Asia/Kolkata when no publish date is supplied.
A missing thumbnail prevents export and leaves the approval available for review.

Each folder is an atomic pointer to a completed immutable version. Re-approval
and staging replace that pointer only after all copied files match reviewed
checksums. The manifest preserves title, generated description (or concept when
unavailable), tags, thumbnail text, source URLs, QA, reviewed hashes and `publish_at`
as metadata only. Old versions stay retained under `.versions` for traceability.

Use **Open export** on a ready review row to open the authenticated local file
list and download the video, thumbnail or manifest. Every open/download checks
current review, QA and file hashes. Changed artifacts or staged bytes invalidate
the export, remove its active pointer, and require review/staging again. Rejecting,
regenerating or re-approving also removes the prior active export. No upload or
platform operation is performed.

## Disclosure and rights review

Before approving a final in Day review, choose whether it requires the platform's
AI disclosure. The choice has no default. Review the actual imagery and narration;
AI assistance alone does not settle the platform requirement. TubeForge records
AI-assisted writing and synthetic narration separately from that decision.
Sources, the existing originality check, and the audio licence trail accompany
the staged manifest. Missing evidence blocks approval and staging. Catalog music
must resolve to its actual licence terms; a file pointer alone is insufficient.
Changing the source/audio evidence invalidates the previous approval and export.
Nothing in this workflow publishes a video or sets a platform disclosure control.

## Channel repetition and cadence

Use the [before-upload checklist](channel-safety-checklist.md) when reviewing.
Day review shows advisory repetition and cadence warnings from the structured
`GET /api/batch-plans/safety-report` response. Repetition covers the selected day
and preceding six days, grouped by channel. Missing render evidence stays unknown.
Hook formulas are simple question/conditional/statement heuristics. Phrase and
word-overlap matches need human judgment; they do not predict platform enforcement.
Cadence covers stored plans across plan IDs, including adjacent days for spacing.
Import preview and commit responses include `cadence`; Batch plans displays those
warnings. Missing or timezone-free publish times cannot be assessed and warn.

Configure `channel_safety` in the application YAML. Defaults are three Shorts per
channel per day, 180 minutes apart, using Asia/Kolkata for day boundaries. These
are local review preferences, not platform limits. Override them per channel:

```yaml
channel_safety:
  defaults: {max_per_day: 3, min_spacing_minutes: 180, timezone: Asia/Kolkata}
  channels:
    engineering: {max_per_day: 2, min_spacing_minutes: 240, timezone: Asia/Kolkata}
  similarity_threshold: 0.7
  repeated_phrase_words: 5
```

The guard warns; it does not block production, move dates, or schedule uploads.

For undated Shorts, the repetition window uses the stored job/topic creation time;
`window_basis` identifies that fallback. Entries without either usable timestamp
are listed in `unassessed_ids`. Cadence still warns that a publish time is missing.

## Queue overview, add videos, topic pack and release schedule (Batch plans page)

Routes (`api/batch_queue.py`, `api/batch_schedule.py`; the integrator registers `register_batch_queue_routes` and
`register_batch_schedule_routes` in `api/app.py`):

- `GET /api/batch-queue`: read-only. Per plan and per short: plain state label, the named approval it waits for, queue
  place and what it waits behind. The queue is strictly FIFO across all plans: the first unfinished job (for example a
  script at `script_approval_required`) blocks every later one, and the message says so. ETA appears only from measured
  `batch_run_finished` timings of finished jobs; otherwise the reason it is unknown is shown.
- `GET /api/batch-queue/presets`: which style presets a new job can choose today (from `pipeline/registry.py`).
- `GET /api/batch-queue/topic-pack`, `POST /api/batch-queue/topic-pack/plan`: builds plan markdown from
  `mahabharat_topic_pack(n, titles)`. Imports nothing, calls no writer or image provider. Estimate shown before any
  import: up to 2 writer calls and 7 images per video; producing stays the existing "Produce selected shorts" action.
- `POST /api/batch-schedule/preview` and `/apply`: sets `publish_at` on the plan's unproduced shorts in queue order
  (uploads per day, slot times, first day, time zone). Metadata only: no upload, no platform post. Preview runs
  `cadence_report` (advisory) plus a slot-in-the-past check. Apply needs the preview's `expected` values and refuses
  with 409 if any short changed or was produced since.

"Add videos" re-imports into the same plan id through the normal import preview; the page says the plan already has N
shorts and that produced shorts never change. Repair notes (`parse_notes` objects and a `notes` list of strings) are
shown as "Fixed automatically", never as failures. The style preset selector (`GET /api/style-presets`) is on Batch
import, the New generation form and the series profile form; nothing is sent when no preset is chosen.
