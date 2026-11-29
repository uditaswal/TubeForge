"""Bounded caption transformations; original text and timing belong to the application."""
from __future__ import annotations

import hashlib
import json
from typing import Literal
import unicodedata

from pydantic import BaseModel, ConfigDict, Field, model_validator, model_serializer


class CaptionPhrase(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    id:str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    text:str=Field(min_length=1,max_length=500)
    start_us:int=Field(strict=True,ge=0)
    end_us:int=Field(strict=True,gt=0,le=180_000_000)

    @model_validator(mode='after')
    def valid_phrase(self):
        if not self.text.strip() or self.end_us<=self.start_us:
            raise ValueError('caption phrase needs text and a positive time interval')
        return self


class ClipCaptionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    operation:Literal['TransformClipCaptionsV1']='TransformClipCaptionsV1'
    video_sha256:str=Field(pattern=r'^[0-9a-f]{64}$')
    source_language:str=Field(pattern=r'^[a-z]{2,3}(?:-[A-Za-z0-9]{2,8})?$')
    mode:Literal['original','romanized','english']='original'
    call_id:str|None=Field(default=None,pattern=r'^[0-9a-f]{32}$')
    phrases:tuple[CaptionPhrase,...]=Field(min_length=1,max_length=120)

    @model_serializer(mode='wrap')
    def serialize(self,handler):
        data=handler(self)
        if self.call_id is None:data.pop('call_id',None)
        return data

    @model_validator(mode='after')
    def valid_request(self):
        if sum(len(p.text) for p in self.phrases)>12000:
            raise ValueError('caption source exceeds 12000 characters')
        ids=[p.id for p in self.phrases]
        if len(set(ids))!=len(ids):raise ValueError('caption phrase ids must be unique')
        if any(b.start_us<a.end_us for a,b in zip(self.phrases,self.phrases[1:])):
            raise ValueError('caption phrases must be ordered and non-overlapping')
        if self.mode=='romanized' and self.source_language not in {'hi','ar'}:
            raise ValueError('romanization supports Hindi and Arabic')
        if self.mode=='english' and self.source_language not in {'hi','ar','en'}:
            raise ValueError('English translation supports Hindi and Arabic; English passes through')
        return self

    @property
    def requires_model(self):
        return self.mode!='original' and not(self.mode=='english' and self.source_language=='en')

    @property
    def identity(self):
        raw=json.dumps(self.model_dump(mode='json'),sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()
        return hashlib.sha256(raw).hexdigest()


class CaptionDisplayLine(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    id:str=Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    text:str=Field(min_length=1,max_length=1000)

    @model_validator(mode='after')
    def nonempty(self):
        if not self.text.strip():raise ValueError('caption display text must not be empty')
        return self


class ClipCaptionOutput(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    lines:tuple[CaptionDisplayLine,...]=Field(min_length=1,max_length=120)


def bind_caption_output(request:ClipCaptionRequest,output:ClipCaptionOutput):
    if [line.id for line in output.lines]!=[phrase.id for phrase in request.phrases]:
        raise ValueError('caption reply must preserve every phrase id and its order')
    if not request.requires_model and any(line.text!=phrase.text for line,phrase in zip(output.lines,request.phrases)):
        raise ValueError('original captions must remain unchanged')
    if request.mode=='romanized':
        if any(c.isalpha() and 'LATIN' not in unicodedata.name(c,'') for line in output.lines for c in line.text):
            raise ValueError('romanized captions must use Latin letters')
    return {'contract':'clip-captions-v1','request_identity':request.identity,'video_sha256':request.video_sha256,
            'source_language':request.source_language,'mode':request.mode,'timing':'line',
            'display_language':'en' if request.mode=='english' else request.source_language,
            'display_script':'source' if request.mode=='original' else 'Latin',
            'review_required':request.requires_model,
            'lines':[{'id':phrase.id,'original_text':phrase.text,'display_text':line.text,
                      'start_us':phrase.start_us,'end_us':phrase.end_us}
                     for phrase,line in zip(request.phrases,output.lines)]}


def original_caption_output(request):
    return ClipCaptionOutput(lines=tuple(CaptionDisplayLine(id=p.id,text=p.text) for p in request.phrases))


class InspectClipCaptionRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',frozen=True)
    operation:Literal['InspectClipCaptionV1']='InspectClipCaptionV1'
    request:ClipCaptionRequest
