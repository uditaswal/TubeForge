"""Typed caption transport with read-only recovery and no automatic paid repair."""
from __future__ import annotations

import asyncio

from tubeforge.domain.clip_captions import ClipCaptionRequest, InspectClipCaptionRequest, ClipCaptionOutput, bind_caption_output, original_caption_output
from tubeforge.providers.content.clip_runner import ClipRunnerTransport, RunnerError, RunnerBudgetError
from tubeforge.providers.content.clip_caption_receipts import CONTRACT, reused
from tubeforge.providers.content.host_runner_protocol import HostRunnerResponse, HostRunnerSuccess, encode_request


class ClipCaptionTransport(ClipRunnerTransport):
    async def query(self,message):
        payload=encode_request(message)
        try:
            raw=await asyncio.to_thread(self._call,str(self.socket_path),payload,self.timeout_seconds)
            response=HostRunnerResponse.model_validate_json(raw)
        except (OSError,ValueError) as error:
            raise RunnerError('The caption runner is unavailable; inspect the attempt before dispatching again') from error
        if not response.ok or response.result is None:
            failure=response.failure
            if failure and failure.code in {'quota_exhausted','allowance_exhausted'}:
                raise RunnerBudgetError('Caption transformation refused by the shared clip allowance: '+failure.message)
            raise RunnerError('Caption transformation or inspection failed; no automatic paid repair was attempted')
        return response.result

    @staticmethod
    def validate(request,result):
        package=result.package
        try:
            output=ClipCaptionOutput.model_validate({'lines':[{'id':line['id'],'text':line['display_text']} for line in package['lines']]})
            bound=bind_caption_output(request,output)
            if package!=bound:raise ValueError('stale or changed caption receipt')
        except (KeyError,TypeError,ValueError) as error:
            raise RunnerError('Caption response does not match the current source, phrases or timing') from error
        return result.model_copy(update={'package':bound})

    async def inspect(self,request:ClipCaptionRequest):
        result=await self.query(InspectClipCaptionRequest(request=request))
        view=result.package
        if (view.get('receipt_contract')!=CONTRACT or view.get('request_identity')!=request.identity
                or view.get('call_id')!=(request.call_id or request.identity)
                or view.get('state') not in {'not_found','not_started','unresolved','failed','succeeded'}):
            raise RunnerError('Caption inspection does not match the current attempt or runner version')
        if view['state']=='succeeded':
            try:self.validate(request,HostRunnerSuccess.model_validate(view['result']))
            except (KeyError,TypeError,ValueError) as error:
                raise RunnerError('Saved caption response is invalid; no new call started') from error
        return view

    async def transform(self, request: ClipCaptionRequest) -> HostRunnerSuccess:
        encode_request(request)  # Reject expanded wire data before any socket access.
        if not request.requires_model:
            return HostRunnerSuccess(package=bind_caption_output(request,original_caption_output(request)),
                                     provenance={'provider':'original-captions','model_calls':0})
        status=await self.budget_status(1)
        if (status.get('caption_contract')!='clip-captions-v1' or request.mode not in status.get('caption_modes',[])
                or status.get('caption_receipts')!=CONTRACT):
            raise RunnerError('The host runner lacks caption recovery support; install the matching runner and restart it.')
        view=await self.inspect(request)
        if view['state']=='succeeded':
            return reused(self.validate(request,HostRunnerSuccess.model_validate(view['result'])))
        if view['state'] in {'unresolved','failed'}:
            raise RunnerError('Caption attempt is failed or unresolved; inspect it before explicitly admitting a new attempt. No automatic paid repair.')
        self.require_budget(status,1)
        return self.validate(request,await self.query(request))
