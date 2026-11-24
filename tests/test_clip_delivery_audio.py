import hashlib
import json
from pathlib import Path
import subprocess
import time
from types import SimpleNamespace

import pytest

from tubeforge.pipeline import clip_delivery
from tubeforge.core.errors import ProviderValidationError
from tubeforge.rendering.loudness import LoudnessCancelled, analyze


@pytest.fixture
def quiet_clip(tmp_path):
    path = tmp_path / 'quiet.mp4'
    subprocess.run(['ffmpeg','-v','error','-y','-f','lavfi','-i','testsrc2=s=64x112:r=10:d=4',
                    '-f','lavfi','-i','sine=frequency=440:sample_rate=48000:duration=4',
                    '-af','volume=0.02','-c:v','libx264','-preset','ultrafast','-threads','1',
                    '-c:a','aac',str(path)],check=True)
    return path


def frame_hashes(path):
    text = subprocess.check_output(['ffmpeg','-v','error','-i',str(path),'-map','0:v:0',
                                    '-f','framemd5','-'],text=True)
    return [line.rsplit(',',1)[-1].strip() for line in text.splitlines() if not line.startswith('#')]


def test_real_audio_correction_preserves_original_and_every_video_frame_and_reuses_verified_cache(quiet_clip, tmp_path, monkeypatch):
    original_hash = hashlib.sha256(quiet_clip.read_bytes()).hexdigest()
    result = clip_delivery.prepare(quiet_clip, tmp_path / 'job')
    assert result != quiet_clip
    assert hashlib.sha256(quiet_clip.read_bytes()).hexdigest() == original_hash
    assert frame_hashes(result) == frame_hashes(quiet_clip)
    duration = float(subprocess.check_output(['ffprobe','-v','error','-show_entries','format=duration',
                                             '-of','default=nw=1:nk=1',str(result)]))
    assert duration <= 4 + 1/30  # encoded audio padding must not cross the clip duration bound
    measured = analyze(result,ffmpeg='ffmpeg',deadline=time.monotonic()+30,cancelled=None,poll_seconds=.1)
    assert -15 <= measured['input_i'] <= -13 and measured['input_tp'] <= -1.5
    monkeypatch.setattr(clip_delivery,'analyze',lambda *a,**k:pytest.fail('valid cached correction was repeated'))
    assert clip_delivery.prepare(quiet_clip,tmp_path/'job') == result
    result.write_bytes(b'changed')
    with pytest.raises(ProviderValidationError,match='changed'):
        clip_delivery.prepare(quiet_clip,tmp_path/'job')


def test_cancelled_correction_never_promotes_output(quiet_clip,tmp_path):
    with pytest.raises(LoudnessCancelled):
        clip_delivery.prepare(quiet_clip,tmp_path/'job',cancelled=lambda:True)
    assert not list((tmp_path/'job').glob('delivery/*.mp4'))


def test_measured_acceptable_clip_is_returned_unchanged(quiet_clip,tmp_path):
    normalized = clip_delivery.prepare(quiet_clip,tmp_path/'first')
    assert clip_delivery.prepare(normalized,tmp_path/'second') == normalized
    assert not (tmp_path/'second/delivery').exists()


def test_worker_adapter_applies_delivery_to_all_outputs_before_reporting_complete(tmp_path,monkeypatch):
    from tubeforge.pipeline.clip_runs import EngineClipRunner
    from tubeforge.core.config import SourceClipConfig
    seen = []
    mapping = '{"source_ranges":[{"start":218.6,"end":245}],"caption_settings":{"enabled":true}}'
    (tmp_path/'one.source_map.json').write_text(mapping)
    def prepare(path,work_dir,**kwargs):
        seen.append(path.name)
        return work_dir/('delivered-'+path.name)
    monkeypatch.setattr(clip_delivery,'prepare',prepare)
    class Engine:
        async def render(self,*args,**kwargs):
            return SimpleNamespace(clips=[{'path':str(tmp_path/'one.mp4')},{'path':str(tmp_path/'two.mp4')}])
    runner = EngineClipRunner(SourceClipConfig())
    monkeypatch.setattr(runner,'_engine',lambda *a:Engine())
    result = runner.render('job',tmp_path,{'source_url':'https://youtu.be/abcdefghijk','clip_count':2,'captions':True})
    assert seen == ['one.mp4','two.mp4']
    assert [Path(item['path']).name for item in result] == ['delivered-one.mp4','delivered-two.mp4']
    assert (tmp_path/'delivered-one.source_map.json').read_text() == mapping
    assert json.loads((tmp_path/'progress.json').read_text())['message'] == 'Complete'


def test_adapter_translates_audio_cancellation(tmp_path,monkeypatch):
    from tubeforge.pipeline.clip_runs import EngineClipRunner
    from tubeforge.clips.cancellation import TaskCancelled
    def cancel(*args,**kwargs): raise LoudnessCancelled()
    monkeypatch.setattr(clip_delivery,'prepare',cancel)
    with pytest.raises(TaskCancelled):
        EngineClipRunner._delivery_clips([{'path':str(tmp_path/'one.mp4')}],tmp_path,lambda:True)


def test_runtime_qa_budget_reaches_audio_correction(quiet_clip,tmp_path,monkeypatch):
    from tubeforge.core import runtime_settings
    from tubeforge.core.config import AppConfig,DatabaseConfig,Settings
    settings = Settings(app=AppConfig(name='t',environment='test'),database=DatabaseConfig(url=f'sqlite:///{tmp_path}/settings.db'))
    store = runtime_settings.RuntimeSettings(tmp_path/'runtime.json')
    store.update('clips.qa_timeout_seconds',17,'operator',settings)
    monkeypatch.setattr(runtime_settings,'shared',lambda:store)
    budgets = []
    def measure(*args,deadline,**kwargs):
        budgets.append(deadline-time.monotonic())
        return {'input_i':-14,'input_tp':-2}
    monkeypatch.setattr(clip_delivery,'analyze',measure)
    assert clip_delivery.prepare(quiet_clip,tmp_path/'job') == quiet_clip
    assert len(budgets) == 1 and 0 < budgets[0] <= 17


def test_identical_video_bytes_from_distinct_source_ranges_keep_distinct_sidecars(quiet_clip,tmp_path):
    from tubeforge.pipeline.clip_runs import EngineClipRunner
    other = tmp_path/'same-video.mp4'
    other.write_bytes(quiet_clip.read_bytes())
    first_map = '{"source_ranges":[{"start":10,"end":14}]}'
    second_map = '{"source_ranges":[{"start":20,"end":24}]}'
    quiet_clip.with_suffix('.source_map.json').write_text(first_map)
    other.with_suffix('.source_map.json').write_text(second_map)
    delivered = EngineClipRunner._delivery_clips([{'path':str(quiet_clip)},{'path':str(other)}],tmp_path/'job',None)
    first,second = [Path(item['path']) for item in delivered]
    assert first != second
    assert first.with_suffix('.source_map.json').read_text() == first_map
    assert second.with_suffix('.source_map.json').read_text() == second_map
