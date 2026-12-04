import json

import pytest
from tubeforge.api.style_presets import register_style_preset_routes
from tubeforge.domain.style_presets import StylePreset, get_preset, load_style_presets, resolve, style_defaults

BASE = {'id': 'x', 'label': 'X', 'pipeline': 'story', 'visual_style': 'cinematic-tech'}


def write(tmp_path, *presets):
    path = tmp_path / 'p.json'
    path.write_text(json.dumps({'presets': list(presets)}))
    return path


def std(**kw):
    return {**BASE, 'id': 'standard', 'label': 'Standard', **kw}


def test_shipped_file_validates():
    presets = load_style_presets()
    assert {'standard', 'tech-explainer', 'mahabharat-epic'} <= set(presets)
    epic = presets['mahabharat-epic']
    assert (epic.pipeline, epic.voice_id, epic.language, epic.recommended_count) == ('illustrated', 'hm_omega', 'hi', 5)
    assert presets['standard'].visual_style == 'cinematic-tech' and presets['standard'].audio_preset == 'standard'


def test_loader_and_default(tmp_path):
    path = write(tmp_path, std(), {**BASE, 'id': 'other'})
    assert set(load_style_presets(path)) == {'standard', 'other'}
    assert get_preset(None, path).id == 'standard'
    assert get_preset('other', path).id == 'other'
    with pytest.raises(KeyError, match='other'):
        get_preset('nope', path)


def test_cross_validation_errors(tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="(?s)'bad'.*pipeline"):
        load_style_presets(write(tmp_path, std(), {**BASE, 'id': 'bad', 'pipeline': 'docu'}))
    import tubeforge.pipeline.registry as registry
    monkeypatch.setattr(registry, 'PIPELINES', tuple(s for s in registry.PIPELINES if s.key != 'kahani'))
    with pytest.raises(ValueError, match="'bad'.*pipeline 'kahani'"):
        load_style_presets(write(tmp_path, std(), {**BASE, 'id': 'bad', 'pipeline': 'kahani'}))
    with pytest.raises(ValueError, match="'bad'.*audio_preset 'nope'"):
        load_style_presets(write(tmp_path, std(), {**BASE, 'id': 'bad', 'audio_preset': 'nope'}))
    with pytest.raises(ValueError, match='duplicate'):
        load_style_presets(write(tmp_path, std(), std()))
    with pytest.raises(ValueError, match='standard'):
        load_style_presets(write(tmp_path, {**BASE, 'id': 'other'}))


def test_model_checks_and_frozen():
    with pytest.raises(ValueError):
        StylePreset(**{**BASE, 'id': 'Bad_ID'})
    with pytest.raises(ValueError):
        StylePreset(**{**BASE, 'language': 'fr'})
    with pytest.raises(ValueError):
        StylePreset(**{**BASE, 'unknown': 1})
    with pytest.raises(ValueError):
        StylePreset(**BASE).label = 'y'


def test_style_defaults_and_resolve():
    epic = get_preset('mahabharat-epic')
    assert style_defaults(epic) == {'visual_style': 'illustrated-cuts', 'audio_preset': 'mahabharat-epic',
                                    'voice_id': 'hm_omega', 'language': 'hi'}
    assert resolve('illustrated-cuts', 'mahabharat-epic').id == 'mahabharat-epic'
    assert resolve('cinematic-tech', None).id == 'standard'
    assert resolve('unknown', 'standard') is None


def test_route_registration_and_payload():
    routes = {}

    class App:
        def get(self, path, **kw):
            def deco(fn):
                routes[path] = fn
                return fn
            return deco

    register_style_preset_routes(App(), object())
    body = routes['/api/style-presets']()
    assert body['default'] == 'standard'
    epic = next(p for p in body['presets'] if p['id'] == 'mahabharat-epic')
    assert epic['audio']['label'] and 'description' in epic['audio']
    assert 'standard' in {a['id'] for a in body['audio_presets']}
