"""YouTube live routing, real extractor shapes, finite resolution and recorder ownership."""
import json
import threading
from types import SimpleNamespace

import pytest

from tubeforge.core import runtime_settings
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.live_clips import sources
from tubeforge.live_clips.sources import SourceError, SourceOffline, StreamHandle, YouTubeLiveProvider, provider_for

REF = 'https://www.youtube.com/live/jQd02qY0i1I'


def metadata(combined=False):
    return {'live_status': 'is_live', 'is_live': True, 'formats': [
        {'vcodec': 'avc1.4D401F', 'acodec': 'mp4a.40.2' if combined else 'none', 'height': 720,
         'protocol': 'm3u8_native', 'url': 'https://video.example/expire/1999999999/video.m3u8'},
        # yt-dlp currently reports an unknown codec for YouTube HLS audio, not mp4a.
        {'vcodec': 'none', 'acodec': None, 'protocol': 'm3u8_native',
         'url': 'https://audio.example/live.m3u8?expire=1999999900'},
        {'vcodec': 'vp09', 'acodec': 'none', 'height': 1080, 'protocol': 'https', 'url': 'https://video.example/dash.webm'},
    ]}


@pytest.fixture
def extractor(monkeypatch, tmp_path):
    shared = runtime_settings.RuntimeSettings(tmp_path/'settings.json')
    monkeypatch.setattr(runtime_settings, '_shared', shared)
    calls = []
    info = metadata()
    def run(args, **kwargs):
        calls.append((args, kwargs))
        return SimpleNamespace(returncode=0, stdout=json.dumps(info), stderr='')
    monkeypatch.setattr(sources.subprocess, 'run', run)
    return info, calls, shared


@pytest.mark.parametrize('url', [REF, 'https://youtu.be/jQd02qY0i1I', 'https://youtube.com/watch?v=jQd02qY0i1I',
                                  'https://youtube.com/@creator/live', 'https://youtube.com/channel/UC123/live'])
def test_youtube_is_selected_before_direct_media(url):
    assert provider_for(url).name == 'youtube'


@pytest.mark.parametrize('url', ['https://youtube.com.evil.example/live/id', 'https://notyoutube.com/live/id',
                                  'http://youtube.com/live/id', 'https://user:pass@youtube.com/live/id'])
def test_youtube_does_not_claim_invalid_or_lookalike_links(url):
    assert not YouTubeLiveProvider().can_handle(url)


def test_separate_hls_streams_have_required_audio_live_edge_and_earliest_expiry(extractor):
    info, calls, _ = extractor
    h = YouTubeLiveProvider().resolve(REF)
    assert h.input_args.count('-i') == 2
    assert info['formats'][0]['url'] in h.input_args and info['formats'][1]['url'] in h.input_args
    assert h.map_args == ('-map','0:v:0','-map','1:a:0')
    assert h.codec_args == ('-c','copy')
    assert h.input_args.count('-live_start_index') == 2 and '-2' in h.input_args
    assert h.input_args[h.input_args.index('-isync')+1] == '0'
    assert h.expires_at == 1999999900
    args = calls[0][0]
    assert '--skip-download' in args and '--dump-single-json' in args
    assert '--live-from-start' not in args


def test_combined_hls_maps_audio_from_the_same_input(extractor):
    info, _, _ = extractor
    info.update(metadata(combined=True))
    h = YouTubeLiveProvider().resolve(REF)
    assert h.input_args.count('-i') == 1 and h.map_args[-1] == '0:a:0'
    assert h.expires_at == 1999999999


@pytest.mark.parametrize('status', ['not_live','was_live','post_live','is_upcoming'])
def test_finished_or_upcoming_videos_are_not_recorded(extractor, status):
    info, _, _ = extractor
    info['live_status'] = status
    with pytest.raises(SourceOffline): YouTubeLiveProvider().resolve(REF)


@pytest.mark.parametrize('fault', ['missing_audio','no_hls','bad_host','bad_metadata'])
def test_unusable_formats_fail_before_ffmpeg(extractor, fault):
    info, _, _ = extractor
    if fault == 'missing_audio': info['formats'] = info['formats'][:1]
    if fault == 'no_hls': info['formats'][0]['protocol'] = 'https'
    if fault == 'bad_host': info['formats'][1]['url'] = 'http://127.0.0.1/private'
    if fault == 'bad_metadata': info['formats'] = None
    with pytest.raises(SourceError): YouTubeLiveProvider().resolve(REF)


def test_channel_profile_resolves_its_live_page(extractor):
    _, calls, _ = extractor
    YouTubeLiveProvider().resolve('https://www.youtube.com/@creator')
    assert calls[0][0][-1] == 'https://www.youtube.com/@creator/live'


def test_settings_overrides_reach_extractor_and_ffmpeg_input(extractor, tmp_path):
    _, calls, shared = extractor
    config = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f'sqlite:///{tmp_path}/test.db'))
    shared.update('live_clips.resolve_timeout_seconds', 25, 'operator', config)
    shared.update('live_clips.read_timeout_seconds', 7, 'operator', config)
    h = YouTubeLiveProvider().resolve(REF)
    args, kwargs = calls[0]
    assert kwargs['timeout'] == 25 and args[args.index('--socket-timeout')+1] == '25'
    assert h.input_args.count('7000000') == 2


@pytest.mark.parametrize('failure', ['offline','error','timeout','missing','invalid'])
def test_failure_states_are_short_and_do_not_disclose_signed_links(monkeypatch, failure):
    def run(*args, **kwargs):
        if failure == 'timeout': raise sources.subprocess.TimeoutExpired('yt-dlp', 1)
        if failure == 'missing': raise FileNotFoundError()
        if failure == 'invalid': return SimpleNamespace(returncode=0, stdout='invalid json', stderr='')
        return SimpleNamespace(returncode=1, stdout='', stderr=('channel is not currently live' if failure == 'offline' else 'Error https://secret.example?sig=hidden-token'))
    monkeypatch.setattr(sources.subprocess, 'run', run)
    with pytest.raises(SourceOffline if failure == 'offline' else SourceError) as exc:
        YouTubeLiveProvider().resolve(REF)
    assert 'hidden-token' not in str(exc.value) and 'secret.example' not in str(exc.value)


def test_slow_resolution_keeps_recording_supervision_responsive_and_stop_prevents_writer(tmp_path, monkeypatch):
    from test_live_recorder import World
    from tubeforge.live_clips.recorder import Recorder
    w = World(tmp_path, monkeypatch)
    entered, release = threading.Event(), threading.Event()
    class SlowYouTube(YouTubeLiveProvider):
        def resolve(self, ref):
            entered.set()
            assert release.wait(5)
            return StreamHandle(('-i','https://example.com/live.m3u8'))
    recorder = Recorder(w.store, None, w.heavy, provider_list=[SlowYouTube()])
    launches = []
    monkeypatch.setattr('tubeforge.live_clips.recorder.subprocess.Popen', lambda *a,**k: launches.append(a))
    recording = w.store.create_recording('u1', REF, 'youtube', 'Live', limits=w.lim)
    try:
        recorder.tick_once()
        assert entered.wait(1)
        # Main loop returns despite an extractor still waiting on the network.
        recorder.tick_once()
        assert not release.is_set() and not launches
        claim = recorder.sessions[recording['id']].claim
        assert w.store.renew(claim, recorder.id, w.lim.lease_seconds)
        w.store.request_stop('u1', recording['id'])
        recorder.tick_once()
        assert w.recording(recording['id'])['state'] == 'stopped'
        release.set()
        recorder.tick_once()
        assert not launches
    finally:
        release.set()
        recorder.shutdown()


def test_ffmpeg_retains_relative_broadcast_time_for_separate_inputs(tmp_path):
    """One input starts a second later on the same source clock; do not zero both."""
    import subprocess
    from tubeforge.live_clips.media import record_command
    video, audio = tmp_path/'video.ts', tmp_path/'audio.ts'
    common = ['ffmpeg','-v','error','-nostdin','-y']
    subprocess.run([*common,'-f','lavfi','-i','testsrc2=duration=2:size=64x64:rate=10',
                    '-vf','setpts=PTS+2/TB','-fps_mode','passthrough','-c:v','libx264','-threads','1',
                    '-muxdelay','0',str(video)],check=True,capture_output=True,timeout=20)
    subprocess.run([*common,'-f','lavfi','-i','sine=frequency=880:sample_rate=48000:duration=1',
                    '-af','asetpts=PTS+3/TB','-c:a','aac','-muxdelay','0',str(audio)],
                   check=True,capture_output=True,timeout=20)
    handle = StreamHandle(('-i',str(video),'-isync','0','-i',str(audio)),map_args=('-map','0:v:0','-map','1:a:0'))
    command = record_command('ffmpeg',handle,tmp_path,segment_seconds=4,start_number=0,run=1)
    subprocess.run(command,check=True,capture_output=True,timeout=20)
    data = json.loads(subprocess.run(['ffprobe','-v','error','-show_streams','-of','json',str(tmp_path/'seg-000000.ts')],
                                   capture_output=True,text=True,check=True,timeout=10).stdout)
    starts = {s['codec_type']:float(s['start_time']) for s in data['streams']}
    assert .9 < starts['audio']-starts['video'] < 1.1
