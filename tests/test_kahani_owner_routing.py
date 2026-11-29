import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tubeforge.core.config import DatabaseConfig
from tubeforge.core.errors import ProviderCancellation, ProviderValidationError
from tubeforge.db.models import Base
from tubeforge.db.repositories import GenerationCacheRepository
from tubeforge.db.session import create_database
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.providers.content.factory import ScriptOwnerRouter
from tubeforge.providers.content.routing_errors import RunnerFallbackFailure
from tubeforge.rendering.kahani.schema import KahaniPlan


def brief():
    return ContentRequest(topic='Rani', angle='Story', target_duration_seconds=55, language='hi', aspect_ratio='9:16',
                          audience='general', prompt_version='m6-content-kahani-v1', voice_id='hf_beta',
                          script_owner='codex', script_routing_mode='automatic',
                          sources=(SourceReference(source_id='s1', url='https://example.org/history', title='History', excerpt='Approved excerpt'),))


def plan():
    raw = json.loads((Path(__file__).parent / 'fixtures/scripts/kahani_good.json').read_text(encoding='utf-8'))
    return KahaniPlan.model_validate(raw)


class FakeWriter:
    def __init__(self, owner, *, failure=None):
        self.provider_name = 'fake-' + owner
        self.owner = owner
        self.config = SimpleNamespace(reservation_seconds=120)
        self.failure = failure
        self.calls = []
        self.saved = None
        self.last_provenance = {'provider': self.provider_name}
        self.last_usage = {'attempts': 1}

    def generate_kahani(self, request, **options):
        self.calls.append((request, options))
        assert request.script_owner == self.owner and request.script_routing_mode is None
        if self.failure:
            raise self.failure
        self.saved = plan()
        return self.saved

    def cached_kahani(self, request, **options):
        return self.saved


@pytest.fixture
def cache(tmp_path):
    db = create_database(DatabaseConfig(url=f'sqlite:///{tmp_path / "routing.db"}'))
    Base.metadata.create_all(db.engine)
    yield GenerationCacheRepository(db.session_factory)
    db.dispose()


def test_safe_fallback_is_durable_and_never_replays_a_writer(cache):
    codex = FakeWriter('codex', failure=RunnerFallbackFailure('runner_unavailable', 'offline', invocation_started=False))
    claude = FakeWriter('claude')
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    first = router.generate_kahani(brief())
    assert router.last_provenance['script_routing']['actual_owner'] == 'claude'
    assert [entry['code'] for entry in router.last_provenance['script_routing']['attempts']] == ['runner_unavailable', 'accepted']
    assert router.generate_kahani(brief()) == first
    assert len(codex.calls) == len(claude.calls) == 1
    with pytest.raises(ProviderValidationError, match='options changed'):
        router.generate_kahani(brief(), next_part_queued=True)
    claude.saved = None
    with pytest.raises(ProviderValidationError, match='does not match'):
        router.generate_kahani(brief())
    assert len(codex.calls) == len(claude.calls) == 1


def test_started_or_cancelled_primary_never_triggers_fallback(cache):
    codex = FakeWriter('codex', failure=RunnerFallbackFailure('runner_unavailable', 'uncertain', invocation_started=True))
    claude = FakeWriter('claude')
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    with pytest.raises(RunnerFallbackFailure):
        router.generate_kahani(brief())
    assert not claude.calls
    codex.failure = ProviderCancellation('cancelled')
    with pytest.raises(ProviderCancellation):
        router.generate_kahani(brief())
    assert not claude.calls


def test_failed_fallback_is_terminal_and_never_replayed(cache):
    codex = FakeWriter('codex', failure=RunnerFallbackFailure('runner_unavailable', 'offline', invocation_started=False))
    claude = FakeWriter('claude', failure=ProviderValidationError('rejected'))
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    with pytest.raises(ProviderValidationError, match='fallback failed'):
        router.generate_kahani(brief())
    with pytest.raises(ProviderValidationError, match='fallback failed'):
        router.generate_kahani(brief())
    assert len(codex.calls) == len(claude.calls) == 1


def test_routing_requires_durable_cache():
    writer = FakeWriter('codex')
    with pytest.raises(ProviderValidationError, match='durable routing cache'):
        ScriptOwnerRouter({'codex': writer}).generate_kahani(brief())
    assert not writer.calls


def test_real_worker_clients_and_router_recover_fake_fallback_from_cache(cache):
    from tubeforge.core.config import CodexProviderConfig
    from tubeforge.providers.content.factory import ClaudeHostRunnerContentProvider
    from tubeforge.providers.content.host_runner import HostRunnerContentProvider
    from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest, HostRunnerResponse, HostRunnerSuccess
    from tubeforge.providers.content.kahani_runner import prepare_kahani

    calls = []
    def offline(path, payload, timeout):
        calls.append('codex-unavailable')
        raise FileNotFoundError('fake unavailable')
    def fake_claude(path, payload, timeout):
        message = GenerateKahaniPlanRequest.model_validate_json(payload)
        calls.append(message.operation)
        prepared = prepare_kahani(message, max_chars=100_000)
        identity = {'resource_hashes': prepared.resource_hashes, 'prompt_sha256': prepared.prompt_sha256,
                    'schema_sha256': prepared.schema_sha256}
        if message.operation == 'PreflightKahaniPlanV1':
            result = HostRunnerSuccess(package={}, provenance={**identity, 'preflight': True,
                'generation_available': True, 'operations': ['GenerateKahaniPlanV1']})
        else:
            result = HostRunnerSuccess(package=plan().model_dump(mode='json'), provenance=identity, usage={'fake': True})
        return HostRunnerResponse(ok=True, result=result).model_dump_json().encode()
    codex = HostRunnerContentProvider(CodexProviderConfig(), cache, transport=offline)
    claude = ClaudeHostRunnerContentProvider(CodexProviderConfig(), cache, transport=fake_claude)
    codex._max_prompt_chars = claude._max_prompt_chars = lambda: 100_000
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    first = router.generate_kahani(brief())
    assert router.last_provenance['script_routing']['actual_owner'] == 'claude'
    assert router.generate_kahani(brief()) == first
    assert calls == ['codex-unavailable', 'PreflightKahaniPlanV1', 'GenerateKahaniPlanV1']
