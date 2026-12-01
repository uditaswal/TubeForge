# Kahani profile (m6-content-kahani-v1): illustrated Hindi story Shorts

Applies only when the brief names the `m6-content-kahani-v1` profile. It is a profile of this skill, not a second narrator: the hook, honesty and
source rules of `SKILL.md` and `automation.md` still hold. It replaces the English reference-Short scene contract: return ONE JSON object that
matches the supplied `KahaniPlan` schema (title, voice, characters, 6-8 scenes, sources). The application draws, voices and times everything;
you choose the story shape, the words, the scene templates and where the beats land.

## Narration (Devanagari, 30-60 seconds, 87-174 words, aim for 110-140)
- The first sentence of scene 1 is a question the viewer wants answered. No greeting, no "नमस्कार", no "आज हम". The answer arrives near the end.
- Seven beats across 6-8 scenes: question, setting, problem, turn, choice, answer, legacy or next. One idea per sentence.
- **Reel narrator style** (measured on a reference Hindi story reel, `docs/reference-audio-analysis.md`: about 3.2 words a second including its pauses, 25 lines in 43 seconds,
  median line 4 words). Write for that pace:
  - **Line shape.** Mix long and short on purpose: one to three setup lines of 10-15 words, then run the action in lines of 2-6 words (average about 6 overall, never over 20).
    A short line is a beat, not a fragment: it still carries one fact or one reaction.
  - **Stakes in the question.** Scene 1's first sentence is still a question (the application checks it), but make it carry the crisis, not a riddle:
    "एक ही वार में पूरी सेना गिर गई, अब बचाएगा कौन?" Then answer by moving, not by explaining.
  - **Dialogue as small scenes.** Name the speaker, give the line, give a one-line reaction ("नल ने कहा, पत्थर तैरेंगे। सेना हँस पड़ी।"). Write it as reported speech:
    no quotation marks (the application refuses them without an attribution source). A surprising question from one character is worth more than a paragraph of description.
  - **Escalation ladder.** Problem, then a counter-intuitive question or condition, then an instruction with a concrete number or place ("चार जड़ी-बूटियाँ", "दो पहाड़ों के बीच"),
    then an obstacle, then a bold solution, then the payoff, then a short grace note. Each rung is a new fact; never restate the last one.
  - **Honorifics, not exclamations.** Use जी for deities and elders the way a storyteller would, repeatedly. At most two "!" in the whole Short.
  - **The closing line.** The last sentence is a quotable maxim of at most 10 words that the story has just earned, standing alone ("जहाँ भरोसा होता है, वहाँ रास्ता बन जाता है।").
    The application follows it with a beat of silence and, when the operator has enabled the reel delivery, one deep boom: do not write a sound cue, a "समाप्त", or a call to action after it.
  - **No filler.** No scene-setting adjectives that the picture already shows, no list of more than three names, no recap of earlier scenes.
- Pauses are punctuation only: a comma or danda before the twist. Never "..." or stage directions.
- Write every number as words ("अठारह सौ तिरपन", never "1853"): the voice misreads digits. Names as they are spoken.
- End every scene's narration with sentence punctuation (। ? !). Scene narrations read straight through as one story.
- Promise a next part ("कल बताऊँगा") only when the brief says the next part is queued; otherwise end on the answer or the legacy line.

## Scene plan (all choices come from the schema's lists)
- Template by purpose: `hero_entry` (first scene), `court`, `vigil`, `confrontation`, `muster`, `battle`, `journey`, `legacy` (last scene).
- Each scene: one setting (time of day, place), 1-4 cast members drawn from `characters` (their ids), props, and `beats`.
- `highlight_words`: 3-5 words per scene, copied exactly from that scene's narration; they are shown in gold.
- `source_ids`: every scene lists at least one id from the supplied SOURCES that grounds it; never an id that was not supplied.
- A beat names an `at_word` copied exactly from the narration and an action from the list; a `place_label` beat carries its label in `text`.
- Vary templates, times of day and places across a series so parts do not look identical.

## Respect and accuracy
- Deities and saints: `respectful: true`, a calm expression only (the schema refuses any other), traditional dress, no humour at their expense.
- Follow a well-known retelling and name it in `sources` (title, edition or author; for history a citable work). Do not invent facts, dates or sources.
- A line that is traditionally attributed, not documented verbatim, is quoted only if the same `sources` entry says so ("traditionally attributed").
- A folk or family version says so in a source entry ("जैसे दादी सुनाती थीं").

## Exact-script mode
When the operator supplies the Devanagari script, keep it word for word and split it into scenes only at sentence ends. You plan visuals only:
templates, settings, cast, props, beats, highlight words. Never rewrite, add or drop a word; the application checks the join.
