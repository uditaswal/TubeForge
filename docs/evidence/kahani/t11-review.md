# T11: first real kahani Short, "हनुमान जी ने पूरा पर्वत क्यों उठाया?" (29 Nov 2026)

Operator go-ahead: topic Sanjeevani, research allowed (answered in the session). **Spend: one script call, one attempt, 44.5 s, $0.17** (model `claude-sonnet-5-5`, runner `host-claude-runner`, isolated runner with its own ledger; `t11-usage.json`). No research call was made through the runner: I found the two sources by web search (free) and captured bounded text with the project's source ingestor. The plan, sources and usage are committed beside this file.

## Result
50-55 s, 1080x1920, Kokoro `hf_beta` (fp32), Whisper forced alignment, clear mix, HyperFrames. `t11-contact-sheet.jpg` (viewed in full), `t11-qa-check.txt` (no FAIL), `t11-audio-report.json`, `t11-onset-check.json`.

| Check | Result |
|---|---|
| `qa_check.py` | 11 PASS, no FAIL. WARN: hook over 14 words, legacy ending, no `reference/timeline.json`, 33 stretches where the bed is within 12 dB of quiet speech |
| Loudness | -14.3 LUFS, true peak -1.92 dBTP |
| T3 thresholds on this Short | CER 0.172 (old baseline 0.676); speech over background 15.05 dB (>= 15); presence/mud -13.45 dB (baseline -17.9: +4.45); voice-stem reverb tail -87 dB |
| Word timing | 14 of 16 lines forced-aligned; **2 lines fell back to the estimate** ("word_count_mismatch": the aligner counts the hyphenated "जड़ी-बूटी" as two words). Onset check on 24 post-pause words: median 20.5 ms, p90 41.7 ms, max 130 ms |

## Creative review of the script (read in full)
Strong: opens on a real question, seven beats in eight scenes, short sentences, calm storyteller register, Hanuman, Rama and Lakshmana are `respectful` with calm expressions, no greeting, numbers avoided, no promise of a next part. Faithful to Valmiki as captured: Jambavan sends Hanuman for four herbs, the herbs make themselves invisible, Hanuman grows angry, he uproots the crest and flies off.

## Open items for the operator (not hidden)
1. **Source-grounding gap: closed with a secondary source (later the same day).** Scenes 7 and 8 (the herbs' fragrance revives Rama, Lakshmana and the army; Hanuman carries the mountain back) were not in the first two captured pages. A third page, hindutone.com "Hanuman and the Sanjeevani Mountain: What Valmiki Says", cites Yuddha Kanda 6.74.73-74 and 6.74.77 for exactly those events; it is now source `s3` (a secondary explainer, labelled as such) and scenes 7-8 cite it. Narration and visuals are unchanged. The produced `content_package.json` was updated without re-rendering; `qa_check.py` still has no FAIL and the Day review disclosure gate reports eligible (nothing missing, originality pass). The operator may still prefer a primary-text citation.
2. **Art is stylised and new.** The bespoke Rani templates cannot stage this cast, so the video uses the new cast-driven stage (`SceneStage.tsx`): Hanuman is a saffron figure with crown, tail and mace; flight, the lifted peak, a vigil with Rama and Lakshmana lying. It is a simple, respectful stylisation, not a detailed devotional portrait. The operator should judge whether the portrayal is acceptable before any use. Visual traits are keyed by character id in `hyperframes_renderer.TRAITS` because the schema has no field for them (a T5/Codex change).
3. **Day review placement.** The worker job kind (T10) is still missing, but it is not needed to get this Short into Day review: `scripts/kahani_import_review.py` (module `pipeline/kahani_review_import.py`, 3 tests) registers a finished folder as an unapproved review item with the real `qa_check.py` result bound to the exact final bytes. Run on the real folder against a throwaway database it showed the Short in `/api/batch-plans/review` as `final_ready` / `needs_review`, no decision, QA exit 0, video available, 8 scenes (`t11-day-review-import.json`). **Not run on the live database: that is the operator's call**, with the worker idle. Command: `PYTHONPATH=src .venv-benchmark/bin/python scripts/kahani_import_review.py artifacts/review/kahani-t11/video --short-id kahani-sanjeevani --db sqlite:///data/tubeforge.db --artifact-root data/artifacts` (run where the live `data/` is mounted; then open `/batch/review`).
4. **Not watched with sound by the operator** (the plan's VERIFIED condition). Page: `artifacts/review/kahani-t11/video/index.html`.
5. Disclosure text, synthetic narration and the AI-assisted script are recorded in the description (`DISCLOSURE_TEXT`); nothing is approved or published.
