# Faceless Shorts and "kahani" reels in TubeForge

28 November 2026 · Status **NOT STARTED** (the skill is installed locally; nothing has been run or rendered)

## What was supplied

1. **Animated Kahani Reels Guide** (PDF, 19 pages, @theharshchouksey). A recipe for Hinglish animated story reels (Ramayan, Mahabharat, Panchatantra, folk tales): one question as the hook, a seven-beat script (question, setting, problem, turn, choice, answer, next part), one fixed visual style per series, 3–4 word captions with one highlighted word, a calm storyteller voice, a daily numbered series. It builds the video with Claude Code and Remotion (SVG drawn in code). Its reach figures (83.8 M views across six reels, 13 Nov 2026) are the author's own screenshots of other pages: unverified, so they are context only.
2. **`faceless-shorts` skill** (zip, 17 MB). A complete code-drawn short generator: `script.json` → local Kokoro voice → Whisper word times → canvas/three.js shots captured in headless Chrome → numpy sound → ffmpeg MP4. Six styles, each with a style guide and a working example: Deep Dive 3D, Night File 3D, Inside Out (2D), Stick Story, Paper Atlas (cut paper, maps), Tall Tale 3D. English only (`am_michael`, `small.en`). Not Remotion; not Hinglish.

## Installed

`.claude/skills/faceless-shorts/` (git-ignored: `/.claude/*` is per-machine; commits never carry it). Start a new Claude session to see it as `faceless-shorts`.

It is deliberately **not** in `.agents/skills/`: that folder is packaged into the wheel and hash-verified, `yt-script` is the only production narration skill (`AGENTS.md`), and 17 MB of vendored three.js, fonts and PNGs would enter every worker image. Not yet run: `scripts/setup.sh` (builds `~/.faceless-shorts/venv`, downloads about 0.9 GB of Kokoro and Whisper models) and `scripts/selftest.sh`. I read the scripts first: the only network access is those model downloads from GitHub/Hugging Face and the optional YouTube step below.

## Conflicts to resolve before anything ships

| Source says | TubeForge rule | Decision |
|---|---|---|
| Skill §5b uploads to the user's channel through Zapier, hosting the MP4 on public temp hosts (litterbox, catbox, uguu) | Never publish outside the Publishing backend; no exact-post permission, no public temp hosting of unreleased video | **Disabled.** Never run §5b. Delivery is Day review, then Publishing. |
| Guide: ElevenLabs voices, emotion tags | Kokoro only; no paid APIs; `[whisper]` is off | Kokoro. Hindi/Hinglish voice quality is **not measured** (see Phase 1). |
| Whisper `small.en` | English-only alignment | Hinglish in Roman script needs a multilingual model, or the existing project aligner; check before promising it. |
| Guide: −14 LUFS, peak under −1 dB | QA: −15..−13 LUFS, TP ≤ −1.5 | Use the project's QA numbers (`qa_check.py`). |
| Guide: post to Instagram | Instagram publishing is **PARKED** (16 Nov) | Target YouTube Shorts; Instagram files stay as drafts. |
| Guide: "switch on the AI label" | `channel_safety.py` disclosure gate | Keep the gate; record the disclosure in the artifact. |
| Guide and skill: Claude writes the script directly | All scripts go through the host runner (40 calls / $8 / 24 h), two attempts per request | Script work goes through `yt-script` and the runner; no call without the operator's go-ahead. |
| Mythology and daily same-template series | Monetization policy: repetitious/template content is a YPP risk; Settings requires verified sources | Each part needs a distinct script and a cited retelling (translation or edition named in `sources`). Plan the cadence against the monetization notes before committing to "one a day". |
| Skill 3D styles need a GPU, else about 2 s per frame | Worker host is headless | Prefer the 2D styles (Inside Out, Stick Story, Paper Atlas) in any automated path. |

## Options considered

- **A. Content layer only.** Adopt the guide's format (question hook, seven beats, series and part numbers, respect rules, style prompts) as a script profile rendered by TubeForge's own renderer. Cheapest, fully inside the existing gates. Does not give the new visual styles.
- **B. Embed the skill's renderer as a worker stage.** Node 22 and Chrome in the worker image, a second Kokoro and Whisper stack, a new artifact contract. Largest change; duplicates audio and QA that already exist.
- **C. Operator-side tool plus import.** Claude makes the short with the skill on the host; the finished MP4, `script.json` and sources enter Day review as an imported item, so approval, checksums, provenance and publishing stay unchanged.

**Recommendation: C first, then A, and B or a native port only if the pilot is worth it.** C costs no new worker infrastructure and tests the one thing unknown: whether the look and voice are good enough. A is where the guide's real value is (hook and series structure).

## Phases (one at a time; each reports acceptance before the next)

**Phase 1: Pilot, no integration.** Operator-approved: run `setup.sh` and `selftest.sh`, then render **one** 2D short (Paper Atlas, English, 30–45 s, real cited topic) from `~/faceless-shorts/`.
Acceptance: SELFTEST PASSED; contact sheet (a frame every 0.5 s) viewed at full size; `qa_check.py` on the output folder; the operator watches it with sound. Also measure, not assume: render time, and whether Kokoro Hindi voices (`hf_*`/`hm_*`) exist in `models/voices-v1.0.bin` and sound acceptable on one Hinglish sentence. Out of scope: any upload, any script call to the runner.
Evidence: contact sheet, QA output, render timings, a one-paragraph verdict. **Decision gate:** continue only if the operator likes the look.

**Phase 2: Import into Day review.** Register an externally rendered MP4 plus `script.json` (lines, sources, voice, music licence) as a batch item: probe and QA it, write `audio-provenance.json` with `audio_licenses`, a disclosure record and checksums, and show script beside sources as today. Approve and Stage stay the operator's click. Reuse the existing batch import and disclosure gate (`pipeline/channel_safety.py`); no new publishing path.
Acceptance: the pilot short appears in `/batch/review`, Approve is enabled only with a complete trail, a checksum change disables it; signed-in checks at 1440/768/390 px; focused API tests.

**Phase 3: Kahani script profile.** Add the seven-beat, question-first, series-aware profile to `yt-script` as a profile (read `doc-internal/CONTENT_SKILLS_CONTRACT.md` first; no second narration skill). Includes series name and part number in the first second, "next part" line only when that part is queued, the respect rules for deities, and a required retelling source. Start in English; Hinglish only after Phase 1 shows an acceptable voice and aligner.
Acceptance: fixtures in `tests/fixtures/scripts/` for a good and a bad kahani script; one live Claude call (provider, calls and cost stated first, operator go-ahead) producing a script the operator reads and approves.

**Phase 4: Series planning in Batch plans.** A series object (name, style, part number, list of questions, cadence) that expands into the existing FIFO batch plan; cadence warnings reuse the import warnings. Part numbers appear in the Day review and the publishing metadata.
Acceptance: import a 3-part series, see three queued topics with part numbers, reject one, parts stay ordered.

**Phase 5 (only on a clear go): native style.** Port one 2D style into `rendering/shorts/` (HyperFrames) so it runs in the worker with project TTS, QA and checkpoints, or run the skill in a container. Decide on the Phase 1 verdict and Phase 2 evidence; do not start earlier.

## Risks to keep visible

- Faith content: a wrong or careless retelling costs trust and monetization; folk versions must say so on screen or in the caption.
- Look-alike risk: the guide names other pages' styles ("Maya Effects" etc.). Original characters and style only, as both documents say.
- Free-tier claims in the guide (Remotion licence up to 3 people, ElevenLabs free tier) do not apply to this stack; no Remotion is used.
- Hinglish is the guide's whole premise and is the least verified part for this stack.

## Next action

Operator decision: approve **Phase 1** (about 0.9 GB download into `~/.faceless-shorts`, one local render, no external calls, no uploads), and say whether the pilot should be English first or include one Hinglish sentence test.
