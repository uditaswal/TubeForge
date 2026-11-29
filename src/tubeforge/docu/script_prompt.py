"""The request that asks Codex CLI (or Claude) for a documentary plan, and the parser that checks the answer.

Nothing here calls a model. ``build_prompt`` returns text, ``output_schema`` returns the JSON Schema for
``codex exec --output-schema``, and ``parse_plan`` turns the reply into a validated ``DocuPlan`` or a list of reasons.
"""
from __future__ import annotations

import json

from pydantic import ValidationError

from .schema import DocuPlan, MAX_SHOT_SECONDS, WORDS_PER_SECOND, length_problems

DEFAULT_STYLE = ("Flat hand-painted editorial illustration, muted warm palette, soft paper texture, clear silhouettes, "
                 "cinematic lighting, consistent character design, no text anywhere in the image")


def build_prompt(topic: str, *, minutes: float = 10.0, style_hint: str = DEFAULT_STYLE, language: str = "en",
                 source_notes: str = "") -> str:
    words = round(minutes * 60 * WORDS_PER_SECOND * 0.93)
    seconds = round(minutes * 60)
    shots = round(minutes * 60 / 8)
    return f"""You write a narrated illustrated documentary. Return ONLY one JSON object that matches the schema.

Topic: {topic}
Length: about {minutes:g} minutes, so about {words} narrated words in total ({words // 25} to {words // 18} scenes of 18-45 words).
Language: {language}. Narration is written for the ear: short spoken sentences, no lists of dates, no stage directions.

Shape:
1. Open with a hook question in the first scene and answer it by the end.
2. Five or six chapters. Each chapter has a story beat with people, stakes and a turn, not a list of events.
3. Close with the payoff that answers the hook, then one line of why it still matters.

Pictures: about {shots} shots in total. A scene lists one to four image ids, shown one after another, so no picture stays
on screen longer than {MAX_SHOT_SECONDS:g} seconds. Reuse an image id when a place or person returns. Image prompts describe
the subject only (people, place, time of day, action, framing); the style is added later, so do not describe the style.
Never ask for text, signs, letters, maps with labels or logos in an image. Use kind "map" for a place the viewer must locate,
described without lettering.
Style (for your information, fixed by the system): {style_hint}
Motion per scene: one of zoom_in, zoom_out, pan_left, pan_right, pan_up, pan_down, hold. Vary it; do not repeat the same one three times in a row.

Facts: use only what the notes below support or what is firmly established; give each factual scene claim_ids that name a
source in "sources". Put every source you relied on in "sources" with a title and URL if you know it. If you are unsure of a
date or a name, leave it out of the narration.

JSON shape (all keys required unless marked optional; ids are lower_snake_case, at least 2 characters):
{{"topic": str, "title": str (under 100 chars), "hook_question": str, "voice": "bm_george", "language": "{language}",
 "style": {{"name": str, "prompt": "<the style above, ending with 'no text anywhere in the image'>"}},
 "sources": [{{"id": "src_one", "title": str, "url": str}}],
 "images": [{{"id": "img_harbour_dawn", "kind": "scene|map|portrait|object|diagram", "prompt": str}}],
 "chapters": [{{"title": str, "scenes": [{{"id": "sc001", "narration": str (12-55 words, ends with . ! or ?),
   "images": ["img_harbour_dawn"], "motion": "zoom_in", "claim_ids": ["src_one"]}}]}}],
 "target_seconds": {seconds}}}
Every image id you list must be used by a scene; every id a scene uses must be listed. Return the JSON only, no commentary.

Notes and sources supplied by the operator:
{source_notes.strip() or "(none: rely on well-established facts and say so in the sources list)"}
"""


def output_schema() -> dict:
    schema = DocuPlan.model_json_schema()
    schema["additionalProperties"] = False
    return schema


def parse_plan(text: str, *, minimum: float = 570.0) -> tuple[DocuPlan | None, list[str]]:
    """(plan, []) when the reply is a valid plan of the right length; (None or the plan, reasons) otherwise."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        return None, ["reply has no JSON object"]
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as error:
        return None, [f"reply is not valid JSON: {error}"]
    try:
        plan = DocuPlan.model_validate(data)
    except ValidationError as error:
        return None, [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in error.errors()[:12]]
    return plan, length_problems(plan, minimum=minimum)
