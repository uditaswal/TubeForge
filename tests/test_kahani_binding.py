import copy
import json
from pathlib import Path

import pytest

from tubeforge.domain.contracts import ContentRequest, SourceReference
from tubeforge.providers.content import kahani
from tubeforge.providers.content.kahani_binding import bind_kahani_output
from tubeforge.rendering.kahani.schema import narration_words

FIX = Path(__file__).parent / 'fixtures' / 'scripts' / 'kahani_good.json'


def plan_data():
    return json.loads(FIX.read_text(encoding='utf-8'))


def request(*, exact=None, voice=None):
    return ContentRequest(topic='Rani', angle='Story', target_duration_seconds=55, language='hi', audience='general',
                          prompt_version=kahani.PROFILE, voice_id=voice, operator_script=exact,
                          exact_script=exact is not None,
                          sources=(SourceReference(source_id='s1', url='https://example.org/history', title='History', excerpt='Approved historical excerpt.'),))


def test_binds_trusted_voice_and_rejects_unknown_source():
    data = plan_data()
    assert bind_kahani_output(data, request(voice='hf_alpha')).voice == 'hf_alpha'
    assert bind_kahani_output(data, request(voice='hm_omega')).voice == 'hm_omega'
    data['scenes'][2]['source_ids'] = ['invented']
    with pytest.raises(ValueError, match='absent from the trusted request'):
        bind_kahani_output(data, request())
    with pytest.raises(ValueError, match='Kahani voice'):
        bind_kahani_output(plan_data(), request(voice='piper'))


def test_research_disabled_allows_missing_sources_but_not_invented_ids():
    data = plan_data()
    for scene in data['scenes']:
        scene['source_ids'] = []
    data['sources'] = []
    unverified = bind_kahani_output(data, request(), verified_sources_required=False)
    assert unverified.sources == ['Operator-provided material (unverified)']
    data['sources'] = plan_data()['sources']
    with pytest.raises(ValueError, match='requires a source ID'):
        bind_kahani_output(data, request())
    data['scenes'][0]['source_ids'] = ['invented']
    with pytest.raises(ValueError, match='absent from the trusted request'):
        bind_kahani_output(data, request(), verified_sources_required=False)


def test_exact_script_replaces_writer_narration_without_craft_rewriting():
    original = plan_data()
    script = ' '.join(scene['narration'] for scene in original['scenes'])
    groups = kahani.split_exact_script(script, len(original['scenes']))
    draft = copy.deepcopy(original)
    for scene, group in zip(draft['scenes'], groups, strict=True):
        scene['narration'] = 'लेखक ने अलग शब्द लिखे हैं।'
        scene['highlight_words'] = list(dict.fromkeys(narration_words(group)))[:3]
        scene['beats'] = []
    result = bind_kahani_output(draft, request(exact=script))
    assert kahani.exact_script_kept(result, script)
    assert all('लेखक ने अलग' not in scene.narration for scene in result.scenes)


def test_verified_mode_rejects_missing_source_excerpts():
    from tubeforge.core.errors import InsufficientSourcesError
    original = request()
    source = original.sources[0].model_copy(update={'excerpt': None})
    without_excerpt = original.model_copy(update={'sources': (source,)})
    with pytest.raises(InsufficientSourcesError):
        bind_kahani_output(plan_data(), without_excerpt)
    assert bind_kahani_output(plan_data(), without_excerpt, verified_sources_required=False)


def test_research_disabled_does_not_require_source_attribution_for_operator_quote():
    data = plan_data()
    data['scenes'][0]['narration'] = '“' + data['scenes'][0]['narration'][:-1] + '”?'
    data['sources'] = []
    for scene in data['scenes']:
        scene['source_ids'] = []
    assert bind_kahani_output(data, request(), verified_sources_required=False)
