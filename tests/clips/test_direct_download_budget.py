from unittest.mock import Mock
from types import SimpleNamespace

import pytest

from tubeforge.clips import youtube_utils as mod
from tubeforge.clips.youtube_proxy import ByteBudget, DownloadBudgetExceeded


@pytest.mark.parametrize('wrapped', [False, True])
def test_direct_fallback_stops_in_flight_without_retrying_or_changing_provider(tmp_path, monkeypatch, wrapped):
    config = SimpleNamespace(youtube_download_provider='yt_dlp', youtube_proxy_url='', youtube_download_max_bytes=100)
    monkeypatch.setattr(mod, 'get_config', lambda: config)
    monkeypatch.setattr(mod, 'YouTubeDownloader', lambda: SimpleNamespace(
        temp_dir=tmp_path, get_optimal_download_options=lambda *args: {}))
    partial = tmp_path / 'abcdefghijk.mp4.part'
    survivor = tmp_path / 'unrelated.mp4'
    survivor.write_bytes(b'preserve')
    config = SimpleNamespace(youtube_download_provider='yt_dlp', youtube_proxy_url='', youtube_download_max_bytes=100)
    monkeypatch.setattr(mod, 'get_config', lambda: config)
    downloader = SimpleNamespace(temp_dir=tmp_path, get_optimal_download_options=lambda *a: {})
    monkeypatch.setattr(mod, 'YouTubeDownloader', lambda: downloader)
    monkeypatch.setattr(mod, 'cookie_options', lambda: {})
    monkeypatch.setattr(mod, 'speed_options', lambda: {})
    monkeypatch.setattr(mod.time, 'sleep', lambda *a: pytest.fail('budget failure must not retry'))
    seen_options = []
    class Client:
        def __init__(self, options):
            seen_options.append(options)
        def __enter__(self): return self
        def __exit__(self, *args): return False
        def download(self, urls):
            partial.write_bytes(b'partial bytes')
            hook = seen_options[-1]['progress_hooks'][-1]
            hook({'status':'downloading','filename':str(partial),'downloaded_bytes':20})
            try:
                hook({'status':'downloading','filename':str(partial),'downloaded_bytes':51})
            except DownloadBudgetExceeded as error:
                if wrapped:
                    raise mod.yt_dlp.utils.DownloadError('wrapped hook failure') from error
                raise
            pytest.fail('download continued after its budget was exceeded')
    factory = Mock(side_effect=Client)
    monkeypatch.setattr(mod.yt_dlp, 'YoutubeDL', factory)
    budget = ByteBudget(100)
    budget.add(50)  # bytes already consumed by audio/section attempts
    with pytest.raises(DownloadBudgetExceeded):
        mod.download_youtube_video('https://www.youtube.com/watch?v=abcdefghijk',budget=budget)
    assert factory.call_count == 1
    assert budget.snapshot() == 101
    assert not partial.exists()
    assert survivor.read_bytes() == b'preserve'
