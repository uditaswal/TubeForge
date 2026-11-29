"""Caption text may change; application-owned source and line timing may not."""
import asyncio
import json
import socket

import pytest

from tubeforge import host_claude_runner as runner
from tubeforge.claude_budget import ClaudeBudget
from tubeforge.clips.runner_model import RunnerError,RunnerBudgetError
from tubeforge.domain.clip_captions import ClipCaptionRequest,ClipCaptionOutput,bind_caption_output
from tubeforge.providers.content.clip_caption_runner import ClipCaptionTransport
from tubeforge.providers.content.host_runner_protocol import ClipCompletionRequest,HostRunnerResponse,HostRunnerSuccess,InspectClipBudgetRequest,encode_request,MAX_REQUEST_BYTES


def request(mode='english',language='hi',**changes):
    return ClipCaptionRequest.model_validate({'video_sha256':'a'*64,'source_language':language,'mode':mode,
        'phrases':[{'id':'p1','text':'नमस्ते दुनिया','start_us':0,'end_us':1200000},
                   {'id':'p2','text':'मेरा नाम अर्जुन है','start_us':1300000,'end_us':3000000}],**changes})


@pytest.fixture
def host(tmp_path,monkeypatch):
    budget=ClaudeBudget(tmp_path/'ledger.jsonl',max_calls=10,max_usd=8,max_usd_per_call=1.5)
    monkeypatch.setattr(runner,'BUDGET',budget)
    monkeypatch.setattr(runner,'clip_call_limit',lambda:3)
    monkeypatch.setattr(runner,'call_claude',lambda *args,**kwargs:pytest.fail('Live calls forbidden'))
    return budget


def model_reply(monkeypatch,raw=None):
    calls=[]
    def fake(prompt,schema,*,model,label,**kwargs):
        runner.BUDGET.check();runner.BUDGET.record(usd=None,label=label)
        runner.BUDGET.record(usd=.05,label='cost',calls=0)
        calls.append({'prompt':prompt,'schema':schema,'label':label})
        return raw or {'lines':[{'id':'p1','text':'Hello, world.'},{'id':'p2','text':'My name is Arjun.'}]},{'total_cost_usd':.05}
    monkeypatch.setattr(runner,'call_claude',fake)
    return calls


def socket_call(path,payload,timeout):
    client,server=socket.socketpair()
    try:
        client.sendall(payload)
        runner.serve_connection(server,None)
        return client.recv(65536)
    finally:
        client.close();server.close()


@pytest.mark.parametrize('mode,language',[('original','hi'),('original','ja'),('english','en')])
def test_original_or_already_english_works_without_socket_or_model_at_exhaustion(host,tmp_path,mode,language):
    host.record(usd=8,label='clips',calls=3)
    before=host.ledger.read_bytes()
    value=request(mode,language)
    transport=ClipCaptionTransport(tmp_path/'unused.sock',call=lambda *args:pytest.fail('No socket needed'))
    result=asyncio.run(transport.transform(value))
    assert [line['display_text'] for line in result.package['lines']]==[p.text for p in value.phrases]
    assert not result.package['review_required']
    assert host.ledger.read_bytes()==before
    assert runner.handle(value,None).provenance['model_calls']==0


def test_typed_socket_transformation_keeps_source_timing_and_counts_one_call(host,monkeypatch,tmp_path):
    calls=model_reply(monkeypatch)
    value=request();before=value.model_dump(mode='json')
    result=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    receipt=result.package
    assert value.model_dump(mode='json')==before
    assert receipt['request_identity']==value.identity and receipt['video_sha256']=='a'*64
    assert receipt['timing']=='line' and receipt['review_required'] is True
    assert receipt['lines'][1]=={'id':'p2','original_text':'मेरा नाम अर्जुन है','display_text':'My name is Arjun.','start_us':1300000,'end_us':3000000}
    assert len(calls)==1 and calls[0]['label']=='clip-captions'
    assert 'quoted' in calls[0]['prompt'].lower() and 'Romanize' not in calls[0]['prompt']
    assert host.usage()==(1,.05) and runner.clip_calls_used()==1
    status=runner.inspect_clip_budget(InspectClipBudgetRequest()).package
    assert status['clip_calls_used']==1 and status['available_calls']==2


def test_romanization_is_latin_script_and_never_changes_original_words(host,monkeypatch):
    model_reply(monkeypatch,{'lines':[{'id':'p1','text':'Namaste duniya'},{'id':'p2','text':'Mera naam Arjun hai'}]})
    receipt=runner.handle(request('romanized'),None).package
    assert receipt['display_script']=='Latin' and receipt['lines'][0]['original_text']=='नमस्ते दुनिया'
    assert receipt['lines'][0]['display_text']=='Namaste duniya'


@pytest.mark.parametrize('raw',[
    {'lines':[{'id':'p1','text':'Only one phrase.'}]},
    {'lines':[{'id':'p2','text':'Second.'},{'id':'p1','text':'First.'}]},
    {'lines':[{'id':'p1','text':'First.','start_us':42},{'id':'p2','text':'Second.'}]},
    {'lines':[{'id':'p1','text':' '},{'id':'p2','text':'Second.'}]},
])
def test_invalid_model_replies_fail_after_one_charged_call_without_repair(host,monkeypatch,raw):
    calls=model_reply(monkeypatch,raw)
    reply=HostRunnerResponse.model_validate_json(socket_call('',encode_request(request()),1))
    assert not reply.ok and reply.failure.code=='invalid_output' and reply.failure.invocation_started
    assert len(calls)==1 and host.usage()==(1,.05)
    assert 'First.' not in reply.failure.message


def test_non_latin_romanization_is_rejected(host,monkeypatch):
    model_reply(monkeypatch,{'lines':[{'id':'p1','text':'नमस्ते'},{'id':'p2','text':'नाम'}]})
    with pytest.raises(ValueError,match='current phrase contract'):runner.handle(request('romanized'),None)
    assert host.usage()[0]==1


def test_transform_and_selection_share_the_clip_allowance(host,monkeypatch):
    calls=model_reply(monkeypatch)
    host.record(usd=None,label='clips',calls=2)
    runner.handle(request(),None)
    assert runner.clip_calls_used()==3
    assert runner.inspect_clip_budget(InspectClipBudgetRequest()).package['available_calls']==0
    for value in (request(call_id='b'*32),ClipCompletionRequest(prompt='selection')):
        reply=HostRunnerResponse.model_validate_json(socket_call('',encode_request(value),1))
        assert not reply.ok and reply.failure.code=='quota_exhausted' and not reply.failure.invocation_started
    assert len(calls)==1 and host.usage()[0]==3


@pytest.mark.parametrize('exhaustion',['spend','calls'])
def test_shared_budget_exhaustion_blocks_transformation_before_cli(host,tmp_path,exhaustion):
    host.record(usd=8 if exhaustion=='spend' else 0,label='cost' if exhaustion=='spend' else 'script',calls=0 if exhaustion=='spend' else 10)
    with pytest.raises(RunnerBudgetError):
        asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(request()))
    assert host.usage()==((0,8) if exhaustion=='spend' else (10,0))


def test_older_runner_is_detected_before_sending_transform(tmp_path):
    seen=[]
    def old(path,payload,timeout):
        seen.append(json.loads(payload)['operation'])
        return HostRunnerResponse(ok=True,result=HostRunnerSuccess(package={'capability':'clip-budget-v1','can_start':True})).model_dump_json().encode()
    with pytest.raises(RunnerError,match='matching runner and restart'):
        asyncio.run(ClipCaptionTransport(tmp_path/'old.sock',call=old).transform(request()))
    assert seen==['InspectClipBudgetV1']


@pytest.mark.parametrize('changed',['video_sha256','request_identity','start_us','original_text'])
def test_transport_rejects_stale_video_phrase_or_timing_receipts(host,monkeypatch,tmp_path,changed):
    model_reply(monkeypatch)
    def tamper(path,payload,timeout):
        raw=socket_call(path,payload,timeout)
        reply=json.loads(raw)
        if json.loads(payload)['operation']=='TransformClipCaptionsV1':
            receipt=reply['result']['package']
            if changed in {'video_sha256','request_identity'}:receipt[changed]='b'*64
            else:receipt['lines'][0][changed]=42 if changed=='start_us' else 'changed source'
        return json.dumps(reply).encode()
    with pytest.raises(RunnerError,match='current source, phrases or timing'):
        asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=tamper).transform(request()))
    assert host.usage()[0]==1


@pytest.mark.parametrize('change',[{'mode':'romanized','source_language':'ja'},{'mode':'english','source_language':'de'},
    {'phrases':[{'id':'x','text':'x'*501,'start_us':0,'end_us':1}]},
    {'phrases':[{'id':'x','text':'x','start_us':0,'end_us':180000001}]},
    {'phrases':[{'id':'x','text':'x','start_us':0,'end_us':100},{'id':'x','text':'y','start_us':100,'end_us':200}]},
    {'phrases':[{'id':'x','text':'x','start_us':0,'end_us':100},{'id':'y','text':'y','start_us':99,'end_us':200}]},
    {'prompt':'unbounded instruction'},{'model':'another-provider'},{'path':'/host/file'}])
def test_request_rejects_unsupported_or_unbounded_fields(change):
    with pytest.raises(ValueError):request(**change)


def test_raw_caption_request_failure_does_not_echo_source_or_start_a_call(host):
    raw=request().model_dump(mode='json');raw['prompt']='PRIVATE_CANARY'
    reply=HostRunnerResponse.model_validate_json(socket_call('',json.dumps(raw).encode(),1))
    assert not reply.ok and not reply.failure.invocation_started
    assert 'PRIVATE_CANARY' not in reply.failure.message
    assert not host.ledger.exists()


def test_original_output_cannot_change_text_and_identity_covers_source_timing():
    value=request('original');before=value.identity
    with pytest.raises(ValueError,match='remain unchanged'):
        bind_caption_output(value,ClipCaptionOutput(lines=[{'id':'p1','text':'changed'},{'id':'p2','text':value.phrases[1].text}]))
    payload=value.model_dump(mode='json');payload['phrases'][0]['end_us']-=1
    assert ClipCaptionRequest.model_validate(payload).identity!=before


def test_maximum_unicode_request_stays_inside_wire_limit():
    phrases=[{'id':'x'*60+f'{i:04d}','text':'😀'*100,'start_us':i*1000000,'end_us':i*1000000+999999} for i in range(120)]
    assert len(encode_request(request(phrases=phrases)))<=MAX_REQUEST_BYTES
    phrases[0]['text']+='x'
    with pytest.raises(ValueError,match='12000'):request(phrases=phrases)



def test_accepted_romanization_uses_latin_display_and_preserves_original_words(host,monkeypatch,tmp_path):
    calls=model_reply(monkeypatch,{'lines':[{'id':'p1','text':'Namaste duniya'},{'id':'p2','text':'Mera naam Arjun hai'}]})
    result=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(request('romanized')))
    assert result.package['display_script']=='Latin' and result.package['display_language']=='hi'
    assert result.package['lines'][0]['original_text']=='नमस्ते दुनिया'
    assert result.package['review_required'] and len(calls)==1


@pytest.mark.parametrize('lines',[
    [{'id':'p1','text':''},{'id':'p2','text':'Name'}],
    [{'id':'p1','text':'Hello'}],
    [{'id':'p2','text':'Name'},{'id':'p1','text':'Hello'}],
    [{'id':'p1','text':'Hello','start_us':0},{'id':'p2','text':'Name'}],
    [{'id':'p1','text':'नमस्ते'},{'id':'p2','text':'दुनिया'}],
])
def test_rejected_romanization_costs_one_call_without_hidden_repair(host,monkeypatch,tmp_path,lines):
    calls=model_reply(monkeypatch,{'lines':lines})
    with pytest.raises(RunnerError,match='no automatic paid repair'):
        asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(request('romanized')))
    assert len(calls)==1 and host.usage()[0]==1


def test_shared_call_exhaustion_blocks_caption_before_cli(host):
    host.record(usd=None,label='script',calls=10)
    result=HostRunnerResponse.model_validate_json(socket_call('',encode_request(request()),1))
    assert not result.ok and result.failure.code=='quota_exhausted' and not result.failure.invocation_started
    assert host.usage()[0]==10


@pytest.mark.parametrize('language,mode,source,display',[
    ('hi','romanized','नमस्ते दुनिया','Namaste duniya'),
    ('ar','romanized','مرحبا بالعالم','Marhaban bil-alam'),
    ('ar','english','مرحبا بالعالم','Hello, world.'),
])
def test_supported_modes_bind_only_display_text(host,monkeypatch,tmp_path,language,mode,source,display):
    value=request(mode,language,phrases=[{'id':'p1','text':source,'start_us':0,'end_us':1200000}])
    model_reply(monkeypatch,{'lines':[{'id':'p1','text':display}]})
    result=asyncio.run(ClipCaptionTransport(tmp_path/'fixture.sock',call=socket_call).transform(value))
    line=result.package['lines'][0]
    assert line['original_text']==source and line['display_text']==display
    assert line['start_us']==0 and line['end_us']==1200000
    assert result.package['display_script']=='Latin' and result.package['review_required']
    assert host.usage()[0]==1


@pytest.mark.parametrize('raw',[
    {'lines':[{'id':'p1','text':'Hello.'}]},
    {'lines':[{'id':'p1','text':' '},{'id':'p2','text':'Other.'}]},
    {'lines':[{'id':'p2','text':'Other.'},{'id':'p1','text':'Hello.'}]},
    {'lines':[{'id':'p1','text':'Hello.','start_us':42},{'id':'p2','text':'Other.'}]},
    {'lines':[{'id':'p1','text':'Hello.'},{'id':'p1','text':'Other.'}]},
])
def test_bad_model_replies_are_charged_once_and_not_repaired_automatically(host,monkeypatch,raw):
    calls=model_reply(monkeypatch,raw)
    reply=HostRunnerResponse.model_validate_json(socket_call('',encode_request(request()),1))
    assert not reply.ok and reply.failure.code=='invalid_output' and reply.failure.invocation_started
    assert len(calls)==1 and host.usage()[0]==1
    assert 'नमस्ते' not in reply.failure.message


def test_romanization_cannot_return_the_untransformed_source_script(host,monkeypatch):
    model_reply(monkeypatch,{'lines':[{'id':'p1','text':'नमस्ते दुनिया'},{'id':'p2','text':'मेरा नाम अर्जुन है'}]})
    reply=HostRunnerResponse.model_validate_json(socket_call('',encode_request(request('romanized')),1))
    assert not reply.ok and reply.failure.code=='invalid_output'
    assert host.usage()[0]==1


def test_wire_expansion_is_rejected_before_even_a_budget_inspection(tmp_path):
    from tubeforge.core.errors import ProviderValidationError
    phrases=[{'id':f'p{i}','text':'\x00'*100,'start_us':i*1000000,'end_us':i*1000000+999999} for i in range(120)]
    value=request(phrases=phrases)
    transport=ClipCaptionTransport(tmp_path/'unused.sock',call=lambda *args:pytest.fail('Oversized wire data must not reach the socket'))
    with pytest.raises(ProviderValidationError,match='runner request limit'):
        asyncio.run(transport.transform(value))
