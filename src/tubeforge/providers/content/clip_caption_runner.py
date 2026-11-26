"""Typed caption transport; no arbitrary prompt and no automatic paid repair."""
from __future__ import annotations

import asyncio

from tubeforge.domain.clip_captions import ClipCaptionRequest, ClipCaptionOutput, bind_caption_output, original_caption_output
from tubeforge.providers.content.clip_runner import ClipRunnerTransport, RunnerError, RunnerBudgetError
from tubeforge.providers.content.host_runner_protocol import HostRunnerResponse, HostRunnerSuccess, encode_request


class ClipCaptionTransport(ClipRunnerTransport):
    async def transform(self, request: ClipCaptionRequest) -> HostRunnerSuccess:
        payload=encode_request(request)
        if not request.requires_model:
            return HostRunnerSuccess(package=bind_caption_output(request,original_caption_output(request)),
                                     provenance={'provider':'original-captions','model_calls':0})
        status=await self.inspect_budget(1)
        if status.get('caption_contract')!='clip-captions-v1' or request.mode not in status.get('caption_modes',[]):
            raise RunnerError('The host runner lacks caption transformation support; install the matching runner and restart it.')
        try:
            raw=await asyncio.to_thread(self._call,str(self.socket_path),payload,self.timeout_seconds)
            response=HostRunnerResponse.model_validate_json(raw)
        except (OSError,ValueError) as error:
            raise RunnerError('The caption runner is unavailable or returned an invalid response') from error
        if not response.ok or response.result is None:
            failure=response.failure
            if failure and failure.code in {'quota_exhausted','allowance_exhausted'}:
                raise RunnerBudgetError('Caption transformation refused by the shared clip allowance: '+failure.message)
            raise RunnerError('Caption transformation failed; no automatic paid repair was attempted')
        package=response.result.package
        try:
            output=ClipCaptionOutput.model_validate({'lines':[{'id':line['id'],'text':line['display_text']} for line in package['lines']]})
            bound=bind_caption_output(request,output)
            if package!=bound:raise ValueError('stale or changed caption receipt')
        except (KeyError,TypeError,ValueError) as error:
            raise RunnerError('Caption response does not match the current source, phrases or timing') from error
        return response.result.model_copy(update={'package':bound})
