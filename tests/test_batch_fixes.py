"""Batch plans use their own sources; built-in music beds no longer fail publication prep."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from tubeforge.batch_plans import BatchShort
from tubeforge.core.config import load_settings
from tubeforge.core.errors import ProviderValidationError
from tubeforge.pipeline.music import NO_MUSIC_NAME, SYNTHESIZED_MUSIC_NAME, catalog_track
from tubeforge.scheduling.batch_requests import build_batch_request, rotated_music_track

TEXT = "Load balancing spreads incoming requests across several servers so no single server is overwhelmed. " * 6


def short(**changes):
    values = dict(id="lb-1", title="Why Load Balancers Exist", concept="How traffic is spread", beats=[{"t": 0, "point": "Hook"}],
                  sources=["https://en.wikipedia.org/wiki/Load_balancing_(computing)"])
    return BatchShort(**(values | changes))


@pytest.fixture
def settings():
    return load_settings(Path("config/default.yaml"))


class Fake:
    def __init__(self, hosts, **kwargs):
        self.hosts = hosts

    def ingest(self, source):
        return SimpleNamespace(excerpt=TEXT)


def test_plan_sources_become_the_evidence_and_no_notes_source_is_needed(settings, monkeypatch):
    monkeypatch.setattr("tubeforge.pipeline.sources.SourceIngestor", Fake)
    request = build_batch_request(short(), settings)
    assert [s.source_id for s in request.sources] == ["plan-source-1"]
    assert request.sources[0].excerpt.startswith("Load balancing spreads") and str(request.sources[0].url).endswith("Load_balancing_(computing)")
    assert request.script_owner in {"codex", "claude"}


def test_an_unreadable_plan_source_falls_back_to_the_research_path(settings, monkeypatch):
    class Broken(Fake):
        def ingest(self, source):
            raise ProviderValidationError("source redirects are not permitted")
    monkeypatch.setattr("tubeforge.pipeline.sources.SourceIngestor", Broken)
    request = build_batch_request(short(), settings)
    assert [s.source_id for s in request.sources] == ["operator-notes"]
    assert request.sources[0].title == "Unverified operator batch brief"


def test_a_plan_without_sources_keeps_the_brief_only_path(settings):
    request = build_batch_request(short(sources=[]), settings)
    assert [s.source_id for s in request.sources] == ["operator-notes"]


def test_built_in_music_beds_are_not_catalog_tracks():
    assert catalog_track(None, None) is None
    assert catalog_track(None, SYNTHESIZED_MUSIC_NAME) is None and catalog_track(None, NO_MUSIC_NAME) is None
    with pytest.raises(ProviderValidationError, match="no approved catalog"):
        catalog_track(None, "Some Track")
    catalog = SimpleNamespace(resolve=lambda name: (_ for _ in ()).throw(ProviderValidationError(f"approved music track is unavailable: {name}")))
    with pytest.raises(ProviderValidationError, match="unavailable"):
        catalog_track(catalog, "Missing Track")
    assert catalog_track(SimpleNamespace(resolve=lambda name: f"record:{name}"), "Real Track") == "record:Real Track"


def test_batch_requests_render_in_the_story_style(settings):
    assert build_batch_request(short(sources=[]), settings).video_style == "story"


def test_music_selection_requires_an_explicit_compatible_mood(settings, monkeypatch):
    tracks = [SimpleNamespace(name="Battle", themes=("war",), collection="mahabharata"),
              SimpleNamespace(name="Sad", themes=("grief",), collection="mahabharata")]
    monkeypatch.setattr("tubeforge.pipeline.music.MusicCatalog.list", lambda self: tracks)
    assert rotated_music_track(short(title="Mahabharata war explained", concept="A simple explanation"), settings) is None
    assert rotated_music_track(short(title="Mahabharata battle scene", concept="A story"), settings) == "Battle"
    assert rotated_music_track(short(title="Mahabharata tragic story", concept="A story"), settings) == "Sad"
    assert rotated_music_track(short(title="Another battle scene", concept="A story"), settings) is None
    assert rotated_music_track(short(title="Mahabharata battle scene", concept="a tragic story"), settings) is None
    request = build_batch_request(short(title="Mahabharata battle scene", concept="A story", sources=[]), settings)
    assert request.music_track == "Battle"


def test_music_rotation_is_actually_wired_into_the_batch_request(settings, monkeypatch):
    monkeypatch.setattr("tubeforge.pipeline.sources.SourceIngestor", Fake)
    # default.yaml's catalog is empty, so there is nothing to rotate into: request.music_track
    # stays unset, same as before M-AU4, and resolves to the synthesized bed at render time.
    request = build_batch_request(short(sources=[], publish_at="2026-11-04T09:00:00+05:30"), settings)
    assert request.music_track is None


def test_batch_operator_choices_reach_existing_studio_request(settings):
    request = build_batch_request(short(sources=[], music_track=NO_MUSIC_NAME,
        script_model='gpt-sol', captions_enabled=False, language='hi',
        ai_guidance='Keep the explanation calm and preserve the source-backed ending.'), settings)
    assert request.music_track == NO_MUSIC_NAME
    assert request.script_owner == 'codex'
    assert request.language == 'hi'
    assert request.captions_enabled is False
    assert any('Keep the explanation calm' in note for note in request.notes)
    assert request.video_style == 'story'


def test_batch_rejects_unavailable_selected_music(settings):
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as error:
        build_batch_request(short(sources=[], music_track='missing-track'), settings)
    assert error.value.status_code == 422


def test_batch_studio_creative_options_reach_same_request_without_publishing_prompt_noise(settings):
    request = build_batch_request(short(sources=[], audience='Hindi epic newcomers', visual_source='stock',
        visual_style='paper-illustration', show_source_credit=True, show_mascot=True, channel_watermark='Series',
        thumbnail_guidance='Show the family tree', description='Private publishing description'), settings)
    assert request.audience == 'Hindi epic newcomers' and request.visual_source == 'stock'
    assert request.visual_style == 'paper-illustration'
    assert request.show_source_credit and request.show_mascot and request.channel_watermark == 'Series'
    assert any('Show the family tree' in note for note in request.notes)
    assert all('Private publishing description' not in note for note in request.notes)


def test_series_music_selection_delegates_to_existing_library(settings, tmp_path, monkeypatch):
    from tubeforge.music_library import catalog
    settings.pipeline.voice.artifact_root=tmp_path/'artifacts'
    root=tmp_path/'music';root.mkdir();(root/'library.json').write_text('{}')
    seen=[]
    monkeypatch.setattr(catalog,'load',lambda path:['existing-library-track'])
    def suggest(tracks,**query):
        seen.append((tracks,query));return [{'file':'epic.mp3'}]
    monkeypatch.setattr(catalog,'suggest',suggest)
    monkeypatch.setattr('tubeforge.pipeline.music.MusicCatalog.list',lambda self:[SimpleNamespace(name='Existing track',path=root/'epic.mp3')])
    assert rotated_music_track(short(title='War story',concept='A battle'),settings)=='Existing track'
    assert seen[0][0]==['existing-library-track'] and seen[0][1]['moods']==['epic']
