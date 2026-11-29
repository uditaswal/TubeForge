import socket
import threading

import pytest
from pydantic import ValidationError

from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest, HostRunnerResponse, encode_request, receive_message


def brief():
    return ContentRequest(topic='Rani', angle='Story', target_duration_seconds=55, language='hi-IN', aspect_ratio='9:16',
                          audience='general', prompt_version='m6-content-kahani-v1', voice_id='hf_beta',
                          sources=(SourceReference(source_id='s1', url='https://example.org/history', title='History', excerpt='Source excerpt'),))


@pytest.mark.parametrize('operation', ['GenerateKahaniPlanV1', 'PreflightKahaniPlanV1'])
def test_kahani_request_round_trips_through_bounded_transport(operation):
    message = GenerateKahaniPlanRequest(operation=operation, request=brief())
    left, right = socket.socketpair()
    with left, right:
        right.sendall(encode_request(message))
        right.shutdown(socket.SHUT_WR)
        assert receive_message(left) == message


@pytest.mark.parametrize('field,value', [('prompt_version', 'm6-content-v8'), ('language', 'en'),
                                        ('aspect_ratio', '16:9'), ('target_duration_seconds', 90), ('voice_id', 'piper')])
def test_request_refuses_wrong_profile_or_format(field, value):
    with pytest.raises(ValidationError):
        GenerateKahaniPlanRequest(request=brief().model_copy(update={field: value}))


def test_request_rejects_untrusted_prompt_and_path_fields():
    with pytest.raises(ValidationError):
        GenerateKahaniPlanRequest.model_validate({'request': brief(), 'prompt': 'override', 'path': '/tmp/out'})


@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
def test_runners_dispatch_kahani_without_using_standard_writer(runner_name, monkeypatch):
    from tubeforge.providers.content.host_runner_protocol import HostRunnerSuccess
    if runner_name == 'codex':
        from tubeforge import host_codex_runner as runner
        monkeypatch.setattr(runner, 'peer_uid', lambda _: runner.WORKER_UID)
        serve = lambda sock: runner.serve_connection(sock)
    else:
        from tubeforge import host_claude_runner as runner
        serve = lambda sock: runner.serve_connection(sock, None)
    monkeypatch.setattr(runner, 'run_request', lambda *a, **k: pytest.fail('standard writer must not run'))
    monkeypatch.setattr(runner, 'run_kahani_request', lambda *a, **k: HostRunnerSuccess(package={'fake': True}))
    job = brief().model_copy(update={'script_owner': runner_name})
    server, client = socket.socketpair()
    with client:
        thread = threading.Thread(target=serve, args=(server,))
        thread.start()
        client.sendall(encode_request(GenerateKahaniPlanRequest(request=job)))
        client.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
        thread.join(timeout=5)
        assert not thread.is_alive()
    response = HostRunnerResponse.model_validate_json(b''.join(chunks))
    assert response.ok and response.result.package == {'fake': True}


@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
@pytest.mark.parametrize('missing_excerpt', [False, True])
def test_host_preflight_returns_hashes_or_missing_source_without_invocation(runner_name, missing_excerpt, tmp_path, monkeypatch):
    from tubeforge.providers.content.kahani_runner import prepare_kahani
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
    monkeypatch.setattr(runner, 'run_request', lambda *a, **k: pytest.fail('standard generation must not run'))
    job = brief().model_copy(update={'script_owner': runner_name})
    if missing_excerpt:
        source = job.sources[0].model_copy(update={'excerpt': None})
        job = job.model_copy(update={'sources': (source,)})
    message = GenerateKahaniPlanRequest(operation='PreflightKahaniPlanV1', request=job)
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
        assert not thread.is_alive()
    response = HostRunnerResponse.model_validate_json(b''.join(chunks))
    if missing_excerpt:
        assert not response.ok and response.failure.code == 'insufficient_sources'
        assert response.failure.invocation_started is False
    else:
        expected = prepare_kahani(message, max_chars=100_000)
        assert response.ok and response.result.provenance['generation_available'] is True
        assert response.result.provenance['prompt_sha256'] == expected.prompt_sha256
        assert response.result.provenance['schema_sha256'] == expected.schema_sha256
        assert response.result.provenance['resource_hashes'] == expected.resource_hashes


@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
def test_one_call_per_attempt_and_exhausted_allowance_is_not_reset(runner_name, tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from types import SimpleNamespace
    from tubeforge.host_codex_runner import AllowanceExhaustedError
    raw = json.loads((Path(__file__).parent / 'fixtures/scripts/kahani_good.json').read_text(encoding='utf-8'))
    calls = []
    if runner_name == 'codex':
        from tubeforge import host_codex_runner as runner
        monkeypatch.setattr(runner, 'bubblewrap_args', lambda workspace: [str(workspace)])
        def fake_process(command, **kwargs):
            calls.append(kwargs['input'])
            (Path(command[0]) / 'content-package.json').write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
            return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
        monkeypatch.setattr(runner.subprocess, 'run', fake_process)
    else:
        from tubeforge import host_claude_runner as runner
        monkeypatch.setattr(runner, 'BUDGET', SimpleNamespace(check=lambda **kwargs: None))
        monkeypatch.setattr(runner, 'claude_binary', lambda: '/not-invoked')
        def fake_claude(prompt, schema, **kwargs):
            assert kwargs['web_search'] is False
            calls.append(prompt)
            return raw, {'total_cost_usd': 0}
        monkeypatch.setattr(runner, 'call_claude', fake_claude)
    job = brief().model_copy(update={'script_owner': runner_name})
    message = GenerateKahaniPlanRequest(request=job)
    first = runner.run_kahani_request(message, root=tmp_path)
    second = runner.run_kahani_request(message, root=tmp_path)
    assert first.package['voice'] == second.package['voice'] == 'hf_beta'
    assert len(calls) == 2 and first.provenance['attempts'] == 1
    # Auxiliary switches must not grant a fresh allowance for the same brief.
    with pytest.raises(AllowanceExhaustedError):
        runner.run_kahani_request(message.model_copy(update={'next_part_queued': True}), root=tmp_path)
    assert len(calls) == 2


@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
@pytest.mark.parametrize('failure', ['owner', 'sources'])
def test_generate_refusal_before_launch_reports_no_invocation(runner_name, failure, monkeypatch):
    if runner_name == 'codex':
        from tubeforge import host_codex_runner as runner
        monkeypatch.setattr(runner, 'peer_uid', lambda _: runner.WORKER_UID)
        serve = lambda sock: runner.serve_connection(sock)
    else:
        from tubeforge import host_claude_runner as runner
        serve = lambda sock: runner.serve_connection(sock, None)
    job = brief().model_copy(update={'script_owner': runner_name})
    if failure == 'owner':
        job = job.model_copy(update={'script_owner': 'claude' if runner_name == 'codex' else 'codex'})
    else:
        job = job.model_copy(update={'sources': (job.sources[0].model_copy(update={'excerpt': None}),)})
    server, client = socket.socketpair()
    with client:
        thread = threading.Thread(target=serve, args=(server,))
        thread.start()
        client.sendall(encode_request(GenerateKahaniPlanRequest(request=job)))
        client.shutdown(socket.SHUT_WR)
        chunks = []
        while chunk := client.recv(65536):
            chunks.append(chunk)
        thread.join(timeout=5)
        assert not thread.is_alive()
    response = HostRunnerResponse.model_validate_json(b''.join(chunks))
    assert not response.ok and response.failure.invocation_started is False
    if failure == 'sources':
        assert response.failure.code == 'insufficient_sources'


@pytest.mark.parametrize('runner_name', ['codex', 'claude'])
def test_invalid_kahani_draft_is_retained_without_automatic_retry(runner_name, tmp_path, monkeypatch):
    import json
    from pathlib import Path
    from types import SimpleNamespace
    from tubeforge.host_codex_runner import RejectedContentError
    raw = json.loads((Path(__file__).parent / 'fixtures/scripts/kahani_good.json').read_text(encoding='utf-8'))
    raw['scenes'][0]['source_ids'] = ['invented-source']
    calls = []
    if runner_name == 'codex':
        from tubeforge import host_codex_runner as runner
        monkeypatch.setattr(runner, 'bubblewrap_args', lambda workspace: [str(workspace)])
        def fake_process(command, **kwargs):
            calls.append(1)
            (Path(command[0]) / 'content-package.json').write_text(json.dumps(raw, ensure_ascii=False), encoding='utf-8')
            return SimpleNamespace(returncode=0, stdout=b'', stderr=b'')
        monkeypatch.setattr(runner.subprocess, 'run', fake_process)
    else:
        from tubeforge import host_claude_runner as runner
        monkeypatch.setattr(runner, 'BUDGET', SimpleNamespace(check=lambda **kwargs: None))
        monkeypatch.setattr(runner, 'claude_binary', lambda: '/not-invoked')
        def fake_claude(*args, **kwargs):
            calls.append(1)
            return raw, {'total_cost_usd': 0}
        monkeypatch.setattr(runner, 'call_claude', fake_claude)
    job = brief().model_copy(update={'script_owner': runner_name})
    with pytest.raises(RejectedContentError) as caught:
        runner.run_kahani_request(GenerateKahaniPlanRequest(request=job), root=tmp_path)
    assert len(calls) == 1
    assert caught.value.result.package['raw_output']['scenes'][0]['source_ids'] == ['invented-source']
    assert 'invented-source' not in str(caught.value)
