"""Restored source timing and exact edits, with no transcription/selection path."""
import asyncio
import json
from pathlib import Path
import subprocess

import pytest

from tubeforge.clips.engine import ClipEngine, ClipRequest, FileClipStore
from tubeforge.clips import revision_source as source
from tubeforge.clips.cancellation import TaskCancelled
from tubeforge.clips.media.render_ranges import resolve_render_ranges
from tubeforge.clips.youtube_source import build_time_map, save_time_map, load_time_map


@pytest.fixture
def media(tmp_path, monkeypatch):
    path=tmp_path/'cache.mp4'
    subprocess.run(['ffmpeg','-v','error','-f','lavfi','-i','testsrc2=s=64x112:r=30:d=4',
                    '-f','lavfi','-i','sine=frequency=500:duration=4','-c:v','libx264',
                    '-threads','1','-c:a','aac','-shortest',str(path)],check=True)
    save_time_map(path,build_time_map([(100,104)]))
    seen=[]
    def materialize(*args,**kwargs):
        seen.append(kwargs)
        return path
    monkeypatch.setattr(source,'materialize_clip_source',materialize)
    request=ClipRequest(url='https://youtube.com/watch?v=abcdefghijk',work_dir=tmp_path/'work')
    segment={'start_time':'101.125','end_time':'103.5','source_ranges':[[101.125,103.5]],'exact_edit':True}
    words={'version':2,'words':[{'text':'Chosen','start':101125,'end':101500},
                               {'text':'ending','start':103000,'end':103500}], 'utterances':[]}
    return request,segment,words,path,seen


def test_restore_preserves_word_origin_and_reuses_source_after_original_is_deleted(media):
    request,segment,words,path,seen=media
    engine=ClipEngine(FileClipStore(request.work_dir/'state'))
    kwargs=dict(video_id='abcdefghijk',segment=segment,transcript_data=words,duration=120)
    first=asyncio.run(engine.prepare_revision(request,**kwargs))
    restored=Path(first.video_path)
    assert restored!=path and restored.read_bytes()==path.read_bytes()
    assert load_time_map(restored).to_local(101.125)==pytest.approx(1.125)
    shifted=json.loads(restored.with_suffix('.transcript_cache.json').read_text())
    assert shifted['words'][0]['start']==1125
    path.unlink()
    again=asyncio.run(engine.prepare_revision(request,**kwargs))
    assert again.video_path==first.video_path and len(seen)==1
    restored.with_suffix('.transcript_cache.json').write_text('{}')
    with pytest.raises(ValueError,match='source changed'):
        asyncio.run(engine.prepare_revision(request,**kwargs))


def test_missing_saved_words_and_cancellation_do_not_download(media):
    request,segment,words,_,seen=media
    engine=ClipEngine(FileClipStore(request.work_dir/'state'))
    with pytest.raises(ValueError,match='word timings'):
        asyncio.run(engine.prepare_revision(request,video_id='abcdefghijk',segment=segment,transcript_data={},duration=120))
    async def cancelled():return True
    with pytest.raises(TaskCancelled):
        asyncio.run(engine.prepare_revision(request,video_id='abcdefghijk',segment=segment,transcript_data=words,duration=120,should_cancel=cancelled))
    assert not seen


def test_incomplete_source_mapping_is_rejected(media):
    request,segment,words,_,_=media
    segment={**segment,'source_ranges':[[101,105]]}
    with pytest.raises(ValueError):
        source.prepare(request,'abcdefghijk',segment,words,duration=120)
    assert not list((request.work_dir/'revision-sources').glob('.preparing-*'))


def test_exact_edits_keep_fractional_starts_and_hard_cut_order(media, monkeypatch):
    _,segment,_,path,_=media
    from tubeforge.clips.media import render_ranges
    monkeypatch.setattr(render_ranges,'snap_clip_start_to_sentence',lambda *a:pytest.fail('exact edit must not snap'))
    monkeypatch.setattr(render_ranges,'extend_keep_ranges_to_sentence_boundary',lambda *a:pytest.fail('exact edit must not extend'))
    value={**segment,'source_ranges':[[2.125,3.5],[.125,1.375]]}
    resolved=resolve_render_ranges(path,value,{'remove_filler_words':True},10)
    assert resolved.keep_ranges==[(2.125,3.5),(.125,1.375)]
    assert resolved.output_offsets==[0,1.375]
    with pytest.raises(ValueError,match='cap'):
        resolve_render_ranges(path,value,None,2)
