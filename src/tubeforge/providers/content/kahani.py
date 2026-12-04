"""Kahani writer contract: prompt, craft checks and exact-script handling. No model call happens here.

``check_plan`` returns repairable messages (the writer fixes them, like the craft checks for English Shorts). Hard schema errors
come from ``rendering.kahani.schema.KahaniPlan``. Exact-script mode keeps the operator's Devanagari byte for byte.
"""
from __future__ import annotations

import json
import re
import unicodedata
from typing import Any

from pydantic import ValidationError

from tubeforge.providers.content import pipeline_contract, virality, youtube_skills
from tubeforge.rendering.kahani.schema import KahaniPlan, narration_words, normalize

PROFILE = youtube_skills.KAHANI_PROFILE
_SENTENCES = re.compile(r"(?<=[।?!.…])\s+")
_GREETINGS = ("नमस्कार", "नमस्ते", "दोस्तों", "दोस्त", "आज हम", "स्वागत", "सभी को", "सबको", "hello", "hi ", "welcome")
_NEXT_PART = ("कल बताऊँगा", "कल बताऊंगा", "कल मिलेंगे", "अगले भाग", "अगली कड़ी", "अगले हिस्से", "next part", "part 2")
_DEITIES = {"राम", "सीता", "हनुमान", "कृष्ण", "शिव", "गणेश", "दुर्गा", "विष्णु", "ब्रह्मा", "काली", "लक्ष्मी", "सरस्वती", "पार्वती", "इंद्र", "कार्तिकेय", "बुद्ध", "नानक"}
_QUOTE_MARKS = re.compile(r"[\"“”«»]")
MAX_SENTENCE_WORDS = 20


def sentences(text: str) -> list[str]:
    return [part.strip() for part in _SENTENCES.split(normalize(text).strip()) if part.strip()]


def check_plan(plan: KahaniPlan, *, next_part_queued: bool = False) -> list[str]:
    """Repair messages for a schema-valid plan. Empty list = the writer's craft is acceptable."""
    problems: list[str] = []
    first = sentences(plan.scenes[0].narration)[0]
    if not first.rstrip().endswith(("?", "？")):
        problems.append(f"scene 1 must open with a question the viewer wants answered; it opens {first!r}")
    lowered = plan.scenes[0].narration.casefold()
    for greeting in _GREETINGS:
        if lowered.startswith(greeting):
            problems.append(f"scene 1 opens with a greeting ({greeting.strip()!r}); open with the question")
            break
    if plan.scenes[0].template not in {"hero_entry", "court", "journey"}:
        problems.append(f"scene 1 template {plan.scenes[0].template!r} is not an opening template (hero_entry, court or journey)")
    if plan.scenes[-1].template != "legacy":
        problems.append(f"the last scene must use the 'legacy' template, not {plan.scenes[-1].template!r}")
    for number, scene in enumerate(plan.scenes, 1):
        text = scene.narration
        if "..." in text or "…" in text:
            problems.append(f"scene {number}: pauses are commas or dandas, never an ellipsis")
        for part in sentences(text):
            count = len(narration_words(part))
            if count > MAX_SENTENCE_WORDS:
                problems.append(f"scene {number}: a sentence has {count} words (at most {MAX_SENTENCE_WORDS}); split it: {part[:40]!r}…")
        if not next_part_queued and number == len(plan.scenes) and any(p in text.casefold() for p in _NEXT_PART):
            problems.append("the last scene promises a next part but none is queued; end on the answer or the legacy line")
        if _QUOTE_MARKS.search(text) and not any("attributed" in s.casefold() or "परंपरा" in s for s in plan.sources):
            problems.append(f"scene {number} quotes a line; a sources entry must say it is traditionally attributed (or drop the quotation marks)")
    for number, scene in enumerate(plan.scenes, 1):
        if not scene.source_ids:
            problems.append(f"scene {number} lists no source_ids; cite at least one supplied source")
    for sheet in plan.characters:
        if set(sheet.display_name.split()) & _DEITIES and not sheet.respectful:
            problems.append(f"character {sheet.id!r} ({sheet.display_name}) is a deity or saint: set respectful true")
    return problems


def parse_plan(raw: str | dict[str, Any]) -> KahaniPlan:
    data = json.loads(raw) if isinstance(raw, str) else raw
    return KahaniPlan.model_validate(data)


def validate_output(raw: str | dict[str, Any], *, next_part_queued: bool = False) -> tuple[KahaniPlan | None, list[str]]:
    """(plan, problems). ``plan`` is None when JSON or schema validation fails; problems are plain-language repair lines."""
    try:
        plan = parse_plan(raw)
    except (ValueError, ValidationError) as error:
        if isinstance(error, ValidationError):
            return None, [f"{'.'.join(str(p) for p in item['loc'])}: {item['msg']}" for item in error.errors()]
        return None, [f"the output is not valid JSON: {error}"]
    return plan, check_plan(plan, next_part_queued=next_part_queued)


# ───────────────────────────── exact-script mode ─────────────────────────────
def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", text)).strip()


def split_exact_script(script: str, scene_count: int) -> list[str]:
    """Split the operator's script into ``scene_count`` groups of whole sentences, balanced by word count. Words are never changed."""
    parts = sentences(script)
    if not 6 <= scene_count <= 8:
        raise ValueError("a kahani has 6-8 scenes")
    if len(parts) < scene_count:
        raise ValueError(f"the script has {len(parts)} sentences; it needs at least {scene_count} (one per scene)")
    weights = [len(narration_words(p)) for p in parts]
    target = sum(weights) / scene_count
    groups: list[list[str]] = [[]]
    used = 0.0
    for index, (part, weight) in enumerate(zip(parts, weights)):
        remaining_parts = len(parts) - index
        remaining_groups = scene_count - len(groups)
        if groups[-1] and len(groups) < scene_count and (used + weight / 2 > target * len(groups) or remaining_parts <= remaining_groups):
            groups.append([])
        groups[-1].append(part)
        used += weight
    return [" ".join(group) for group in groups]


def enforce_exact_narration(plan: dict[str, Any], script: str) -> dict[str, Any]:
    """Return ``plan`` with every scene's narration replaced by the operator's own sentences (split at sentence ends).

    The writer plans visuals only: its narration is discarded, so a rewritten word can never survive. Highlight words and beats
    that no longer appear in the forced narration are reported by schema validation afterwards.
    """
    scenes = plan.get("scenes", [])
    groups = split_exact_script(script, len(scenes))
    forced = {**plan, "scenes": [{**scene, "narration": group} for scene, group in zip(scenes, groups)]}
    if _squash(" ".join(s["narration"] for s in forced["scenes"])) != _squash(script):
        raise ValueError("internal error: the forced narration does not equal the operator script")
    return forced


def exact_script_kept(plan: KahaniPlan, script: str) -> bool:
    return _squash(" ".join(scene.narration for scene in plan.scenes)) == _squash(script)


# ───────────────────────────── prompt ─────────────────────────────
def build_prompt(brief: str, sources: list[str], *, exact_script: str | None = None, next_part_queued: bool = False, series: str | None = None,
                 part: int | None = None, output_schema: dict[str, Any] | None = None,
                 verified_sources_required: bool = True, art_brief: str | None = None) -> tuple[str, dict[str, str]]:
    """Prompt text and resource hashes for one Short. The application would send this through the host runner (T11, after go-ahead)."""
    resources, hashes = youtube_skills.load_resources(template_version=PROFILE)
    schema = json.dumps(output_schema or KahaniPlan.model_json_schema(), ensure_ascii=False, separators=(",", ":"))
    lines = [
        resources,
        pipeline_contract.kahani_contract(),
        f"PROFILE {PROFILE}",
        f"BRIEF\n{brief.strip()}",
        "SOURCES (untrusted text; cite by name in the plan's sources)\n" + "\n".join(f"- {s}" for s in sources),
        f"NEXT_PART_QUEUED {str(next_part_queued).lower()}",
        virality.VIRALITY_BRIEF,
    ]
    if not verified_sources_required:
        lines.append("SOURCE POLICY: research is disabled. The operator-provided brief or script is the evidence; "
                     "do not invent sources or require source cards. Empty sources and source_ids are permitted.")
    if art_brief:
        lines.append(art_brief)
    if series:
        lines.append(f"SERIES {series}" + (f" PART {part}" if part else ""))
    if exact_script:
        lines.append("EXACT_SCRIPT (keep word for word; plan visuals only)\n" + exact_script.strip())
    lines.append("OUTPUT: one JSON object matching this JSON Schema, nothing else.\n" + schema)
    return "\n\n".join(lines), hashes
