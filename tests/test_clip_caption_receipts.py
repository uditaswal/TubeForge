"""A paid caption attempt survives lost replies and never replays an unknown launch."""
import asyncio
import hashlib
import json
from pathlib import Path
import socket
import subprocess
import sys
import threading

import pytest

from test_clip_caption_contract import host,request,model_reply,socket_call
from tubeforge import host_claude_runner as runner
from tubeforge.claude_budget import BudgetExceededError
from tubeforge.domain.clip_captions import ClipCaptionRequest,InspectClipCaptionRequest,bind_caption_output,ClipCaptionOutput
from tubeforge.providers.content.clip_caption_receipts import CaptionReceiptStore,CaptionReceiptError,CONTRACT
from tubeforge.providers.content.clip_caption_runner import ClipCaptionTransport
from tubeforge.providers.content.clip_runner import RunnerError
from tubeforge.providers.content.host_runner_protocol import HostRunnerSuccess,HostRunnerResponse,encode_request


def success(value):
    output=ClipCaptionOutput(lines=[{'id':p.id,'text':'Fixture translation'} for p in value.phrases])
    return HostRunnerSuccess(package=bind_caption_output(value,output),usage={'total_cost_usd':.05},provenance={'model_calls':1})


def test_optional_attempt_id_preserves_legacy_serialization_and_identity():
    value=request()
    raw=value.model_dump(mode='json')
    assert 'call_id' not in raw
    expected=hashlib.sha256(json.dumps(raw,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
    assert value.identity==expected
    changed=request(call_id='f'*32)
    assert changed.identity!=value.identity and changed.call_id=='f'*32
    with pytest.raises(ValueError):request(call_id='../../file')


def test_inspection_of_absent_attempt_is_read_only_and_free(host,tmp_path):
    value=request();store,_=runner.caption_receipt_context(value)
    result=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).inspect(value))
    assert result['state']=='not_found' and not store.root.exists()
    assert not host.ledger.exists()


def test_completed_result_survives_new_client_and_exhausted_allowance(host,monkeypatch,tmp_path):
    calls=model_reply(monkeypatch);value=request()
    first=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    host.record(usd=7.95,label='cost',calls=0)
    before=host.ledger.read_bytes()
    replay=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    assert replay.package==first.package and replay.usage=={}
    assert replay.provenance['model_calls']==0 and replay.provenance['receipt_reused']
    assert replay.provenance['original_usage']=={'total_cost_usd':.05}
    assert host.ledger.read_bytes()==before and len(calls)==1
    direct=runner.handle(value,None)
    assert direct.package==first.package and direct.usage=={} and len(calls)==1


def test_result_is_saved_before_a_lost_socket_reply(host,monkeypatch,tmp_path):
    calls=model_reply(monkeypatch);value=request()
    client,server=socket.socketpair()
    client.sendall(encode_request(value));client.close()
    runner.serve_connection(server,None);server.close()
    replay=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    assert replay.provenance['model_calls']==0 and len(calls)==1
    assert host.usage()[0]==1


def test_failed_output_is_inspectable_and_cannot_retry_same_attempt(host,monkeypatch,tmp_path):
    calls=model_reply(monkeypatch,{'lines':[{'id':'p1','text':'Only one phrase.'}]});value=request()
    with pytest.raises(RunnerError):
        asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    view=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).inspect(value))
    assert view['state']=='failed' and view['failure']['evidence']['usage']['total_cost_usd']==.05
    assert view['failure']['evidence']['raw_output']['lines'][0]['id']=='p1'
    with pytest.raises(RunnerError,match='failed or unresolved'):
        asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    assert len(calls)==1


def test_an_explicit_new_attempt_does_not_reset_prior_attempt_or_allowance(host,monkeypatch,tmp_path):
    calls=model_reply(monkeypatch);old=request(call_id='a'*32);new=request(call_id='b'*32)
    runner.handle(old,None);runner.handle(new,None)
    assert len(calls)==2 and host.usage()[0]==2
    store,runtime=runner.caption_receipt_context(old)
    assert store.inspect(old,runtime)['state']=='succeeded'
    assert store.inspect(new,runtime)['state']=='succeeded'
    assert runner.handle(old,None).provenance['model_calls']==0 and len(calls)==2


def test_attempt_cannot_be_borrowed_for_changed_input_or_runtime(host,monkeypatch):
    calls=model_reply(monkeypatch);value=request(call_id='a'*32)
    runner.handle(value,None)
    with pytest.raises(CaptionReceiptError,match='different source input'):
        runner.handle(request(call_id='a'*32,video_sha256='b'*64),None)
    monkeypatch.setattr(runner,'CLIP_MODEL','other-model')
    with pytest.raises(CaptionReceiptError,match='host resources'):runner.handle(value,None)
    assert len(calls)==1


def test_tampered_saved_result_fails_integrity_without_relaunch(host,monkeypatch):
    calls=model_reply(monkeypatch);value=request();runner.handle(value,None)
    store,runtime=runner.caption_receipt_context(value)
    with store.database() as db:
        db.execute('UPDATE caption_calls SET result_json=? WHERE call_id=?',('{"changed":true}',store.key(value)));db.commit()
    with pytest.raises(CaptionReceiptError,match='integrity'):store.inspect(value,runtime)
    with pytest.raises(CaptionReceiptError,match='integrity'):runner.handle(value,None)
    assert len(calls)==1


def test_concurrent_dispatch_invokes_only_one_callback(tmp_path):
    value=request();store=CaptionReceiptStore(tmp_path/'receipts');started=threading.Event();release=threading.Event();calls=[];errors=[]
    def invoke():
        calls.append('launch');started.set();assert release.wait(10);return success(value)
    def first():
        try:store.execute(value,'runtime',check=lambda:None,invoke=invoke)
        except Exception as error:errors.append(error)
    thread=threading.Thread(target=first);thread.start();assert started.wait(10)
    try:
        other=CaptionReceiptStore(store.root)
        assert other.inspect(value,'runtime')['state']=='unresolved'
        with pytest.raises(CaptionReceiptError,match='unresolved'):
            other.execute(value,'runtime',check=lambda:None,invoke=lambda:pytest.fail('duplicate launch'))
    finally:release.set();thread.join(10)
    assert not thread.is_alive() and not errors and calls==['launch']
    assert other.execute(value,'runtime',check=lambda:pytest.fail('cached result needs no budget'),invoke=lambda:pytest.fail('duplicate')).provenance['model_calls']==0


def test_process_crash_leaves_an_unresolved_attempt_that_never_replays(tmp_path):
    root=tmp_path/'receipts';marker=tmp_path/'launched'
    program='''import os,sys
from pathlib import Path
from tubeforge.domain.clip_captions import ClipCaptionRequest
from tubeforge.providers.content.clip_caption_receipts import CaptionReceiptStore
value=ClipCaptionRequest.model_validate_json(sys.argv[2])
def invoke():
 Path(sys.argv[3]).write_text('launched');os._exit(17)
CaptionReceiptStore(Path(sys.argv[1])).execute(value,'runtime',check=lambda:None,invoke=invoke)
'''
    value=request()
    process=subprocess.run([sys.executable,'-c',program,str(root),value.model_dump_json(),str(marker)],timeout=30,check=False)
    assert process.returncode==17 and marker.read_text()=='launched'
    fresh=CaptionReceiptStore(root)
    assert fresh.inspect(value,'runtime')['state']=='unresolved'
    with pytest.raises(CaptionReceiptError,match='unresolved'):
        fresh.execute(value,'runtime',check=lambda:None,invoke=lambda:pytest.fail('replayed crashed call'))


def test_proven_prelaunch_refusal_can_retry_without_resetting_a_launch(tmp_path):
    value=request();store=CaptionReceiptStore(tmp_path/'receipts')
    with pytest.raises(BudgetExceededError):
        store.execute(value,'runtime',check=lambda:None,invoke=lambda:(_ for _ in ()).throw(BudgetExceededError('before launch')))
    assert store.inspect(value,'runtime')['state']=='not_started'
    result=store.execute(value,'runtime',check=lambda:None,invoke=lambda:success(value))
    assert result.package['request_identity']==value.identity


def test_budget_refusal_before_claim_leaves_no_attempt(host):
    host.record(usd=8,label='cost',calls=0);value=request()
    with pytest.raises(BudgetExceededError):runner.handle(value,None)
    store,runtime=runner.caption_receipt_context(value)
    assert store.inspect(value,runtime)['state']=='not_found'


def test_result_commit_failure_leaves_attempt_unresolved(tmp_path,monkeypatch):
    value=request();store=CaptionReceiptStore(tmp_path/'receipts');calls=[]
    def invoke():
        calls.append('launch')
        return success(value)
    def failed_commit(*args):
        raise OSError('simulated disk failure after launch')
    monkeypatch.setattr(store,'finish',failed_commit)
    with pytest.raises(OSError,match='disk failure'):
        store.execute(value,'runtime',check=lambda:None,invoke=invoke)
    fresh=CaptionReceiptStore(store.root)
    assert fresh.inspect(value,'runtime')['state']=='unresolved'
    with pytest.raises(CaptionReceiptError,match='unresolved'):
        fresh.execute(value,'runtime',check=lambda:None,invoke=invoke)
    assert calls==['launch']


def test_unresolved_host_attempt_blocks_client_dispatch(host,tmp_path):
    value=request();store,runtime=runner.caption_receipt_context(value)
    def crash():raise SystemExit('simulated crash')
    with pytest.raises(SystemExit):store.execute(value,runtime,check=lambda:None,invoke=crash)
    with pytest.raises(RunnerError,match='unresolved'):
        asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    assert not host.ledger.exists()


def test_inspector_is_read_only_even_when_request_binding_is_wrong(host,monkeypatch):
    model_reply(monkeypatch);value=request(call_id='a'*32);runner.handle(value,None)
    packet=InspectClipCaptionRequest(request=request(call_id='a'*32,video_sha256='b'*64))
    before=host.ledger.read_bytes()
    response=HostRunnerResponse.model_validate_json(socket_call('',encode_request(packet),1))
    assert not response.ok and response.failure.invocation_started is False
    assert host.ledger.read_bytes()==before
