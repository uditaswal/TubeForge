import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from tubeforge.core.config import CodexProviderConfig, DatabaseConfig
from tubeforge.core.errors import ProviderValidationError
from tubeforge.db.models import Base, GenerationCacheRecord
from tubeforge.db.repositories import GenerationCacheRepository
from tubeforge.db.session import create_database
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.providers.content.factory import ClaudeHostRunnerContentProvider
from tubeforge.providers.content.host_runner import HostRunnerContentProvider
from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest, HostRunnerResponse, HostRunnerSuccess
from tubeforge.providers.content.kahani_runner import prepare_kahani


def job(owner='codex'):
    return ContentRequest(topic='Rani', angle='Story', target_duration_seconds=55, language='hi', aspect_ratio='9:16',
                          audience='general', prompt_version='m6-content-kahani-v1', voice_id='hf_beta', script_owner=owner,
                          sources=(SourceReference(source_id='s1', url='https://example.org/history', title='History', excerpt='Approved excerpt'),))


@pytest.fixture
def database(tmp_path):
    db = create_database(DatabaseConfig(url=f'sqlite:///{tmp_path / "cache.db"}'))
    Base.metadata.create_all(db.engine)
    yield db
    db.dispose()


def response(ok=True, *, package=None, provenance=None, failure=None):
    result = HostRunnerSuccess(package=package or {}, provenance=provenance or {}, usage={'fake': True})
    return HostRunnerResponse(ok=ok, result=result, failure=failure).model_dump_json().encode()


def transport_for(*, stale=False, reject=False):
    calls = []
    raw = json.loads((Path(__file__).parent / 'fixtures/scripts/kahani_good.json').read_text(encoding='utf-8'))
    def transport(path, payload, timeout):
        message = GenerateKahaniPlanRequest.model_validate_json(payload)
        calls.append(message.operation)
        prepared = prepare_kahani(message, max_chars=100_000)
        identity = {'resource_hashes': prepared.resource_hashes, 'prompt_sha256': prepared.prompt_sha256,
                    'schema_sha256': prepared.schema_sha256}
        if message.operation == 'PreflightKahaniPlanV1':
            if stale:
                identity['schema_sha256'] = 'stale'
            return response(provenance={**identity, 'preflight': True, 'generation_available': True,
                                        'operations': ['GenerateKahaniPlanV1']})
        if reject:
            return response(False, package={'raw_output': raw}, provenance=identity,
                            failure={'code': 'quality_rejected', 'message': 'draft rejected', 'invocation_started': True})
        return response(package=raw, provenance=identity)
    return transport, calls


def make_provider(database, owner, transport):
    cls = HostRunnerContentProvider if owner == 'codex' else ClaudeHostRunnerContentProvider
    provider = cls(CodexProviderConfig(), GenerationCacheRepository(database.session_factory), transport=transport)
    provider._max_prompt_chars = lambda: 100_000
    return provider


@pytest.mark.parametrize('owner', ['codex', 'claude'])
def test_fake_generation_preflights_once_and_reuses_validated_cache(database, owner):
    transport, calls = transport_for()
    provider = make_provider(database, owner, transport)
    first = provider.generate_kahani(job(owner))
    second = provider.generate_kahani(job(owner))
    assert first == second and first.voice == 'hf_beta'
    assert calls == ['PreflightKahaniPlanV1', 'GenerateKahaniPlanV1']
    assert provider.last_provenance['prompt_version'] == 'm6-content-kahani-v1'
    with pytest.raises(ProviderValidationError, match='differ'):
        provider.generate_kahani(job(owner), next_part_queued=True)
    assert len(calls) == 2


def test_stale_preflight_refuses_before_reservation_or_invocation(database):
    transport, calls = transport_for(stale=True)
    provider = make_provider(database, 'codex', transport)
    with pytest.raises(ProviderValidationError, match='differ'):
        provider.generate_kahani(job())
    assert calls == ['PreflightKahaniPlanV1']
    with database.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(GenerationCacheRecord)) == 0


def test_rejected_draft_is_saved_and_policy_switch_does_not_reset_allowance(database):
    transport, calls = transport_for(reject=True)
    provider = make_provider(database, 'codex', transport)
    for verified in (True, False):
        with pytest.raises(ProviderValidationError, match='draft rejected'):
            provider.generate_kahani(job(), verified_sources_required=verified)
    with pytest.raises(ProviderValidationError, match='two-attempt limit'):
        provider.generate_kahani(job())
    assert calls.count('GenerateKahaniPlanV1') == 2
    with database.session_factory() as session:
        row = session.scalar(select(GenerationCacheRecord))
        assert row.invocation_count == 2 and row.state == 'exhausted'
        failure = json.loads(row.failure_json)
        assert failure['rejected_result']['package']['raw_output']['scenes']


def test_kahani_research_uses_standard_preflight_but_keeps_kahani_brief(database):
    from tubeforge.providers.content.host_runner_protocol import GenerateShortsScriptRequest
    calls = []
    def transport(path, payload, timeout):
        message = GenerateShortsScriptRequest.model_validate_json(payload)
        calls.append((message.operation, message.request.prompt_version))
        if message.operation == 'PreflightContentV1':
            from tubeforge.providers.content.prompts import build_content_prompt, prompt_evidence
            from tubeforge.providers.content.youtube_skills import preflight
            prompt = build_content_prompt(message.request, template_version=message.request.prompt_version, max_chars=100_000)
            return response(provenance={'preflight': True, 'operations': ['ResearchSourcesV1'],
                                        'resource_hashes': preflight(template_version=message.request.prompt_version),
                                        'prompt_sha256': prompt_evidence(prompt)['prompt_sha256']})
        return response(package={'status': 'ready', 'assessment': 'Supported', 'sources': []})
    provider = make_provider(database, 'codex', transport)
    provider.research_sources(job())
    assert calls == [('PreflightContentV1', 'm6-content-v7'), ('ResearchSourcesV1', 'm6-content-kahani-v1')]


def test_kahani_cache_key_ignores_source_capture_metadata():
    from datetime import UTC, datetime
    first = job()
    captured = first.sources[0].model_copy(update={'retrieved_at': datetime(2026, 11, 29, tzinfo=UTC), 'content_sha256': 'a' * 64})
    second = first.model_copy(update={'sources': (captured,)})
    assert GenerationCacheRepository.cache_key(first, 'host-codex-runner', 'model', first.prompt_version) == GenerationCacheRepository.cache_key(second, 'host-codex-runner', 'model', second.prompt_version)


def test_kahani_research_rejects_stale_preflight_before_research(database):
    calls = []
    def transport(path, payload, timeout):
        message = json.loads(payload)
        calls.append(message['operation'])
        return response(provenance={'preflight': True, 'operations': ['ResearchSourcesV1'],
                                    'resource_hashes': {}, 'prompt_sha256': 'stale'})
    provider = make_provider(database, 'codex', transport)
    with pytest.raises(ProviderValidationError, match='research preflight differs'):
        provider.research_sources(job())
    assert calls == ['PreflightContentV1']
