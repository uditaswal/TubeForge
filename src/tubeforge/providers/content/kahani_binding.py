"""Bind an untrusted Kahani writer response to a trusted job request.

This is a validation boundary only: it neither invokes a model nor starts a job.
"""
from __future__ import annotations

import json
from typing import Any, get_args

from tubeforge.domain.contracts import ContentRequest
from tubeforge.providers.content import kahani
from tubeforge.rendering.kahani.schema import KahaniPlan, Voice


def bind_kahani_output(raw: str | dict[str, Any], request: ContentRequest, *,
                       verified_sources_required: bool = True, next_part_queued: bool = False) -> KahaniPlan:
    """Validate a plan, restoring exact narration and rejecting untrusted source IDs.

    When source research is disabled, missing citations are not a gate: the
    operator's notes or script are the evidence. References to nonexistent IDs
    still fail, since they would misrepresent the saved request's provenance.
    """
    try:
        value = json.loads(raw) if isinstance(raw, str) else raw
    except (ValueError, TypeError) as error:
        raise ValueError('Kahani output must be a JSON object') from error
    if not isinstance(value, dict):
        raise ValueError('Kahani output must be a JSON object')
    if not verified_sources_required and (value.get('sources') is None or value.get('sources') == []):
        value = {**value, 'sources': ['Operator-provided material (unverified)']}
    if verified_sources_required:
        from tubeforge.providers.content.output import require_source_excerpts
        require_source_excerpts(request)
    if request.exact_script:
        value = kahani.enforce_exact_narration(value, request.operator_script or '')
    plan = KahaniPlan.model_validate(value)
    selected_voice = request.voice_id or 'hf_beta'
    if selected_voice not in get_args(Voice):
        raise ValueError('choose a supported Kahani voice for Hindi')
    plan = plan.model_copy(update={'voice': selected_voice})
    known_ids = {source.source_id for source in request.sources}
    supported_ids = {source.source_id for source in request.sources if source.excerpt and source.excerpt.strip()}
    for number, scene in enumerate(plan.scenes, 1):
        if set(scene.source_ids) - known_ids:
            raise ValueError(f'scene {number} cites source IDs absent from the trusted request')
        if verified_sources_required and not scene.source_ids:
            raise ValueError(f'scene {number} requires a source ID from the trusted request')
        if verified_sources_required and set(scene.source_ids) - supported_ids:
            raise ValueError(f'scene {number} cites a source without a supplied excerpt')
    problems = kahani.check_plan(plan, next_part_queued=next_part_queued)
    if request.exact_script:
        # Exact narration belongs to the operator; only visual respect rules apply.
        problems = [problem for problem in problems if problem.startswith('character ')]
    if not verified_sources_required:
        problems = [problem for problem in problems if 'lists no source_ids' not in problem
                    and 'quotes a line; a sources entry must say' not in problem]
    if problems:
        raise ValueError('Kahani plan failed validation: ' + '; '.join(problems))
    return plan
