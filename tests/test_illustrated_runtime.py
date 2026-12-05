"""Illustrated writer runtime: protocol, host client, router and runner dispatch. Fakes only; no model or runner call."""
import json
import socket
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from tubeforge.core.config import CodexProviderConfig, DatabaseConfig
from tubeforge.core.errors import InsufficientSourcesError, ProviderCancellation, ProviderValidationError
from tubeforge.db.models import Base, GenerationCacheRecord
from tubeforge.db.repositories import GenerationCacheRepository
from tubeforge.db.session import create_database
from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.providers.content import illustrated
from tubeforge.providers.content.factory import ClaudeHostRunnerContentProvider, ScriptOwnerRouter
from tubeforge.providers.content.host_runner import HostRunnerContentProvider
from tubeforge.providers.content.host_runner_protocol import (
    GenerateIllustratedPlanRequest, HostRunnerResponse, HostRunnerSuccess, encode_request, receive_message)
from tubeforge.providers.content.illustrated_runner import prepare_illustrated
from tubeforge.providers.content.routing_errors import RunnerFallbackFailure

RAW = json.loads((Path(__file__).parent / 'fixtures/illustrated_example.json').read_text(encoding='utf-8'))
SOURCE = SourceReference(source_id='shantanu-ganga', title=RAW['sources'][0]['title'], url=RAW['sources'][0]['url'],
                         excerpt='Fixture synopsis: Ganga sets a condition before marrying Shantanu.')


def job(owner='codex', mode=None, **update):
    base = ContentRequest(topic='Shantanu and Ganga', angle='Why he broke his promise', target_duration_seconds=60,
                          aspect_ratio='9:16', language='hi-IN', audience='Hindi viewers', prompt_version=illustrated.PROFILE,
                          sources=(SOURCE,), voice_id='hm_omega', script_owner=owner, script_routing_mode=mode)
    return base.model_copy(update=update)


@pytest.fixture
def database(tmp_path):
    db = create_database(DatabaseConfig(url=f'sqlite:///{tmp_path / "cache.db"}'))
    Base.metadata.create_all(db.engine)
    yield db
    db.dispose()


def response(ok=True, *, package=None, provenance=None, failure=None):
    result = HostRunnerSuccess(package=package or {}, provenance=provenance or {}, usage={'fake': True})
    return HostRunnerResponse(ok=ok, result=result, failure=failure).model_dump_json().encode()


def transport_for(*, stale=False, reject=False, raw=RAW):
    calls = []

    def transport(path, payload, timeout):
        message = GenerateIllustratedPlanRequest.model_validate_json(payload)
        calls.append(message.operation)
        prepared = prepare_illustrated(message, max_chars=100_000)
        identity = {'resource_hashes': prepared.resource_hashes, 'prompt_sha256': prepared.prompt_sha256,
                    'schema_sha256': prepared.schema_sha256}
        if message.operation == 'PreflightIllustratedPlanV1':
            if stale:
                identity['schema_sha256'] = 'stale'
            return response(provenance={**identity, 'preflight': True, 'generation_available': True,
                                        'operations': ['GenerateIllustratedPlanV1']})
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


# ------------------------------------------------------------------ protocol
@pytest.mark.parametrize('operation', ['GenerateIllustratedPlanV1', 'PreflightIllustratedPlanV1'])
def test_request_round_trips_and_does_not_decode_as_another_operation(operation):
    message = GenerateIllustratedPlanRequest(operation=operation, request=job())
    left, right = socket.socketpair()
    with left, right:
        right.sendall(encode_request(message))
        right.shutdown(socket.SHUT_WR)
        assert receive_message(left) == message


@pytest.mark.parametrize('update', [{'prompt_version': 'm6-content-kahani-v1'}, {'language': 'en'}, {'aspect_ratio': '16:9'},
                                    {'exact_script': True, 'operator_script': 'राजा।'}])
def test_request_refuses_wrong_profile_or_format(update):
    with pytest.raises(ValidationError):
        GenerateIllustratedPlanRequest(request=job().model_copy(update=update))


def test_request_rejects_untrusted_prompt_and_path_fields():
    with pytest.raises(ValidationError):
        GenerateIllustratedPlanRequest.model_validate({'request': job(), 'prompt': 'override', 'path': '/tmp/out'})


def test_existing_operation_ids_are_unchanged():
    from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest
    assert GenerateKahaniPlanRequest.model_fields['operation'].default == 'GenerateKahaniPlanV1'
    assert GenerateIllustratedPlanRequest.model_fields['operation'].default == 'GenerateIllustratedPlanV1'


# ------------------------------------------------------------------ prepare
def test_prepare_is_deterministic_and_policy_aware():
    one = prepare_illustrated(GenerateIllustratedPlanRequest(request=job()), max_chars=100_000)
    assert one == prepare_illustrated(GenerateIllustratedPlanRequest(request=job()), max_chars=100_000)
    with pytest.raises(InsufficientSourcesError):
        prepare_illustrated(GenerateIllustratedPlanRequest(
            request=job(sources=(SOURCE.model_copy(update={'excerpt': None}),))), max_chars=100_000)
    off = prepare_illustrated(GenerateIllustratedPlanRequest(
        request=job(sources=()), verified_sources_required=False), max_chars=100_000)
    assert 'Empty sources and source_ids are allowed' in off.prompt
    with pytest.raises(ProviderValidationError, match='prompt limit'):
        prepare_illustrated(GenerateIllustratedPlanRequest(request=job()), max_chars=10)


# ------------------------------------------------------------------ host client
@pytest.mark.parametrize('owner', ['codex', 'claude'])
def test_generation_preflights_once_and_reuses_validated_cache(database, owner):
    transport, calls = transport_for()
    provider = make_provider(database, owner, transport)
    first = provider.generate_illustrated(job(owner))
    second = provider.generate_illustrated(job(owner))
    assert first == second and first.voice == 'hm_omega'
    assert calls == ['PreflightIllustratedPlanV1', 'GenerateIllustratedPlanV1']
    assert provider.cached_illustrated(job(owner)) == first
    assert provider.last_provenance['prompt_version'] == illustrated.PROFILE
    assert len(calls) == 2


def test_stale_preflight_refuses_before_reservation_or_invocation(database):
    transport, calls = transport_for(stale=True)
    provider = make_provider(database, 'codex', transport)
    with pytest.raises(ProviderValidationError, match='differ'):
        provider.generate_illustrated(job())
    assert calls == ['PreflightIllustratedPlanV1']
    with database.session_factory() as session:
        assert session.scalar(select(func.count()).select_from(GenerationCacheRecord)) == 0


def test_rejected_draft_is_saved_and_repairs_stay_inside_the_two_attempt_allowance(database):
    transport, calls = transport_for(reject=True)
    provider = make_provider(database, 'codex', transport)
    for verified in (True, False):  # a policy switch must not reset the allowance
        with pytest.raises(ProviderValidationError, match='draft rejected'):
            provider.generate_illustrated(job(), verified_sources_required=verified)
    with pytest.raises(ProviderValidationError, match='two-attempt limit'):
        provider.generate_illustrated(job())
    assert calls.count('GenerateIllustratedPlanV1') == 2
    with database.session_factory() as session:
        row = session.scalar(select(GenerationCacheRecord))
        assert row.invocation_count == 2 and row.state == 'exhausted'
        assert json.loads(row.failure_json)['rejected_result']['package']['raw_output']['scenes']


def test_invalid_writer_output_is_bound_locally_and_counts_as_an_attempt(database):
    bad = {**RAW, 'scenes': RAW['scenes'][:6]}
    transport, calls = transport_for(raw=bad)
    provider = make_provider(database, 'codex', transport)
    with pytest.raises(ProviderValidationError, match='failed validation'):
        provider.generate_illustrated(job())
    with pytest.raises(ProviderValidationError, match='failed validation'):
        provider.generate_illustrated(job())
    with pytest.raises(ProviderValidationError, match='two-attempt limit'):
        provider.generate_illustrated(job())
    assert calls.count('GenerateIllustratedPlanV1') == 2


def test_wrong_owner_is_refused_before_any_call(database):
    transport, calls = transport_for()
    provider = make_provider(database, 'codex', transport)
    with pytest.raises(ProviderValidationError, match='script owner'):
        provider.generate_illustrated(job('claude'))
    assert calls == []


def test_research_uses_standard_preflight_but_keeps_illustrated_brief(database):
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
    make_provider(database, 'codex', transport).research_sources(job())
    assert calls == [('PreflightContentV1', 'm6-content-v7'), ('ResearchSourcesV1', illustrated.PROFILE)]


# ------------------------------------------------------------------ router
class FakeWriter:
    def __init__(self, owner, *, failure=None):
        self.provider_name, self.owner, self.failure = 'fake-' + owner, owner, failure
        self.config = SimpleNamespace(reservation_seconds=120)
        self.calls, self.saved = [], None
        self.last_provenance, self.last_usage = {'provider': self.provider_name}, {'attempts': 1}

    def generate_illustrated(self, request, **options):
        self.calls.append((request, options))
        assert request.script_owner == self.owner and request.script_routing_mode is None
        if self.failure:
            raise self.failure
        self.saved = illustrated.parse_plan(RAW, sources=[SOURCE])
        return self.saved

    def cached_illustrated(self, request, **options):
        return self.saved


def test_safe_fallback_is_durable_and_never_replays_a_writer(database):
    cache = GenerationCacheRepository(database.session_factory)
    codex = FakeWriter('codex', failure=RunnerFallbackFailure('runner_unavailable', 'offline', invocation_started=False))
    claude = FakeWriter('claude')
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    first = router.generate_illustrated(job(mode='automatic'))
    assert router.last_provenance['script_routing']['actual_owner'] == 'claude'
    assert router.generate_illustrated(job(mode='automatic')) == first
    assert len(codex.calls) == len(claude.calls) == 1
    with pytest.raises(ProviderValidationError, match='options changed'):
        router.generate_illustrated(job(mode='automatic'), next_part_queued=True)
    claude.saved = None
    with pytest.raises(ProviderValidationError, match='does not match'):
        router.generate_illustrated(job(mode='automatic'))
    assert len(codex.calls) == len(claude.calls) == 1


def test_started_or_cancelled_primary_never_falls_back_and_cache_is_required(database):
    cache = GenerationCacheRepository(database.session_factory)
    codex = FakeWriter('codex', failure=RunnerFallbackFailure('runner_unavailable', 'uncertain', invocation_started=True))
    claude = FakeWriter('claude')
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    with pytest.raises(RunnerFallbackFailure):
        router.generate_illustrated(job(mode='automatic'))
    codex.failure = ProviderCancellation('cancelled')
    with pytest.raises(ProviderCancellation):
        router.generate_illustrated(job(mode='automatic'))
    assert not claude.calls
    with pytest.raises(ProviderValidationError, match='durable routing cache'):
        ScriptOwnerRouter({'codex': FakeWriter('codex')}).generate_illustrated(job(mode='automatic'))


def test_direct_owner_without_routing_mode_calls_the_writer_once(database):
    writer = FakeWriter('codex')
    router = ScriptOwnerRouter({'codex': writer}, GenerationCacheRepository(database.session_factory))
    assert router.generate_illustrated(job()).voice == 'hm_omega'
    assert len(writer.calls) == 1
    with pytest.raises(ProviderValidationError, match='does not support Illustrated'):
        ScriptOwnerRouter({'codex': SimpleNamespace(config=None)}).generate_illustrated(job())


def test_real_clients_and_router_recover_fake_fallback_from_cache(database):
    cache = GenerationCacheRepository(database.session_factory)
    transport, calls = transport_for()

    def offline(path, payload, timeout):
        calls.append('codex-unavailable')
        raise FileNotFoundError('fake unavailable')
    codex = HostRunnerContentProvider(CodexProviderConfig(), cache, transport=offline)
    claude = ClaudeHostRunnerContentProvider(CodexProviderConfig(), cache, transport=transport)
    codex._max_prompt_chars = claude._max_prompt_chars = lambda: 100_000
    router = ScriptOwnerRouter({'codex': codex, 'claude': claude}, cache)
    first = router.generate_illustrated(job(mode='automatic'))
    assert router.generate_illustrated(job(mode='automatic')) == first
    assert calls == ['codex-unavailable', 'PreflightIllustratedPlanV1', 'GenerateIllustratedPlanV1']


# ------------------------------------------------------------------ runner dispatch
@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
def test_runners_dispatch_illustrated_without_the_standard_or_kahani_writer(runner_name, monkeypatch):
    if runner_name == 'codex':
        from tubeforge import host_codex_runner as runner
        monkeypatch.setattr(runner, 'peer_uid', lambda _: runner.WORKER_UID)
        serve = lambda sock: runner.serve_connection(sock)
    else:
        from tubeforge import host_claude_runner as runner
        serve = lambda sock: runner.serve_connection(sock, None)
    monkeypatch.setattr(runner, 'run_request', lambda *a, **k: pytest.fail('standard writer must not run'))
    monkeypatch.setattr(runner, 'run_kahani_request', lambda *a, **k: pytest.fail('Kahani writer must not run'))
    monkeypatch.setattr(runner, 'run_illustrated_request', lambda *a, **k: HostRunnerSuccess(package={'fake': True}))
    server, client = socket.socketpair()
    with client:
        thread = threading.Thread(target=serve, args=(server,))
        thread.start()
        client.sendall(encode_request(GenerateIllustratedPlanRequest(request=job(runner_name))))
        client.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
        thread.join(timeout=5)
        assert not thread.is_alive()
    reply = HostRunnerResponse.model_validate_json(b''.join(chunks))
    assert reply.ok and reply.result.package == {'fake': True}


@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
def test_host_preflight_returns_matching_identity_without_invocation(runner_name, tmp_path, monkeypatch):
    if runner_name == 'codex':
        from tubeforge import host_codex_runner as runner
        monkeypatch.setattr(runner, 'peer_uid', lambda _: runner.WORKER_UID)
        monkeypatch.setattr(runner, 'RUNNER_ROOT', tmp_path)
        monkeypatch.setattr(runner, 'bubblewrap_args', lambda _: [])
        serve = lambda sock: runner.serve_connection(sock)
    else:
        from tubeforge import host_claude_runner as runner
        monkeypatch.setattr(runner, 'claude_binary', lambda: '/not-invoked')
        serve = lambda sock: runner.serve_connection(sock, None)
    monkeypatch.setattr(runner, 'consume_invocation', lambda *a, **k: pytest.fail('preflight must not consume a call'))
    message = GenerateIllustratedPlanRequest(operation='PreflightIllustratedPlanV1', request=job(runner_name))
    server, client = socket.socketpair()
    with client:
        thread = threading.Thread(target=serve, args=(server,))
        thread.start()
        client.sendall(encode_request(message))
        client.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
        thread.join(timeout=5)
    reply = HostRunnerResponse.model_validate_json(b''.join(chunks))
    prepared = prepare_illustrated(message, max_chars=60_000)
    assert reply.ok and reply.result.provenance['prompt_sha256'] == prepared.prompt_sha256
    assert reply.result.provenance['schema_sha256'] == prepared.schema_sha256
    assert 'GenerateIllustratedPlanV1' in reply.result.provenance['operations']


def test_wrong_runner_owner_is_refused_before_invocation():
    from tubeforge import host_claude_runner
    from tubeforge.providers.content.host_runner_protocol import IllustratedBeforeInvocation
    with pytest.raises(IllustratedBeforeInvocation):
        host_claude_runner.run_illustrated_request(GenerateIllustratedPlanRequest(request=job('codex')))
