"""Runner-side Illustrated preflight: the same bounded prompt and identity on worker and host. No model call happens here."""
from __future__ import annotations

from tubeforge.providers.content.host_runner_protocol import GenerateIllustratedPlanRequest
from tubeforge.providers.content.illustrated import PreparedIllustrated, prepare_illustrated as _prepare


def prepare_illustrated(request: GenerateIllustratedPlanRequest, *, max_chars: int) -> PreparedIllustrated:
    return _prepare(request.request, max_chars=max_chars, verified_sources_required=request.verified_sources_required)
