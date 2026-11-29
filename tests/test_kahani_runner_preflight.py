import json
from pathlib import Path

import jsonschema
import pytest

from tubeforge.core.errors import InsufficientSourcesError, ProviderValidationError
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest
from tubeforge.providers.content.kahani_runner import prepare_kahani
from tubeforge.rendering.kahani.schema import KahaniPlan


def request(*, excerpt='A supplied historical excerpt.', exact=None, verified=True):
    job = ContentRequest(topic='Rani', angle='Story', target_duration_seconds=55, language='hi', aspect_ratio='9:16',
                         audience='general', prompt_version='m6-content-kahani-v1', voice_id='hf_beta',
                         sources=(SourceReference(source_id='s1', url='https://example.org/history', title='History', excerpt=excerpt),),
                         operator_script=exact, exact_script=exact is not None)
    return GenerateKahaniPlanRequest(request=job, verified_sources_required=verified)


def test_prompt_schema_and_resource_identity_are_deterministic():
    one = prepare_kahani(request(), max_chars=100_000)
    two = prepare_kahani(request(), max_chars=100_000)
    assert one == two
    assert 's1' in one.prompt and 'A supplied historical excerpt.' in one.prompt
    assert 'yt-script/kahani-v1.md' in one.resource_hashes
    data = json.loads((Path(__file__).parent / 'fixtures/scripts/kahani_good.json').read_text(encoding='utf-8'))
    plan = KahaniPlan.model_validate(data).model_dump(mode='json')
    jsonschema.validate(plan, one.schema)
    plan['unexpected'] = True
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(plan, one.schema)


def test_sources_policy_and_exact_script_are_explicit():
    with pytest.raises(InsufficientSourcesError):
        prepare_kahani(request(excerpt=None), max_chars=100_000)
    prepared = prepare_kahani(request(excerpt=None, exact='पहला प्रश्न? अगला वाक्य।', verified=False), max_chars=100_000)
    assert 'research is disabled' in prepared.prompt
    assert 'EXACT_SCRIPT' in prepared.prompt and 'पहला प्रश्न?' in prepared.prompt
    assert prepared.schema['properties']['sources']['minItems'] == 0
    with pytest.raises(ProviderValidationError, match='prompt limit'):
        prepare_kahani(request(), max_chars=10)
