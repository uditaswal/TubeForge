import pytest

from tubeforge.batch_plans import BatchShort
from tubeforge.core.config import AppConfig, DatabaseConfig, Settings
from tubeforge.scheduling.batch_requests import build_batch_request, build_kahani_request


def test_kahani_batch_request_keeps_voice_and_exact_operator_script(tmp_path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'test.db'}"),
        pipeline={'video_generation': {'default_preset': 'shorts', 'presets': {'shorts': {'aspect_ratio': '9:16', 'duration_seconds': 60}}}})
    short = BatchShort(id='story', title='Story', concept='The story', profile='kahani', voice_id='hf_alpha',
                       narration='यह कहानी है।', script_mode='exact')
    result = build_kahani_request(short, settings)
    assert result.prompt_version == 'm6-content-kahani-v1' and result.language == 'hi'
    assert result.voice_id == 'hf_alpha' and result.exact_script and result.operator_script == 'यह कहानी है।'
    assert result.review_mode == 'manual' and result.music_track is None
    assert result.target_duration_seconds == 60 and result.script_fit_notes == ()
    long_script = ' '.join(f'यह वाक्य {i} बहुत लंबा है।' for i in range(45))
    exact = build_kahani_request(short.model_copy(update={'narration': long_script}), settings)
    assert exact.exact_script and exact.operator_script == long_script and exact.script_fit_notes == ()
    # Pipeline routing stays in the typed request; writer notes contain the
    # creative brief rather than duplicate routing/publishing configuration.
    import json
    brief = json.loads(result.notes[0].split(': ', 1)[1])
    assert brief == {'title': 'Story', 'concept': 'The story'}
    assert build_batch_request(short, settings) == result
    assert build_kahani_request(short.model_copy(update={'length_s': 60}), settings).target_duration_seconds == 60
    with pytest.raises(ValueError, match='30 and 60'):
        build_kahani_request(short.model_copy(update={'length_s': 61}), settings)
    with pytest.raises(ValueError):
        BatchShort(id='bad', title='Bad', concept='Bad', profile='kahani', voice_id='invalid')


def test_optional_kahani_voice_does_not_change_existing_batch_identity(tmp_path):
    import json
    from tubeforge.db.batch_plans import BatchPlanRepository
    from tubeforge.db.models import Base, TopicRecord
    from tubeforge.db.session import create_database
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'legacy.db'}"))
    Base.metadata.create_all(db.engine)
    try:
        repo = BatchPlanRepository(db.session_factory)
        short = BatchShort(id='old', title='Old', concept='Existing plan')
        assert repo.import_shorts([short], commit=True)[0]['action'] == 'created'
        with db.session_factory.begin() as session:
            row = session.get(TopicRecord, 'batch-old')
            saved = json.loads(row.options_json)['batch_plan']
            assert 'voice_id' not in saved and 'profile' not in saved
            row.status = 'generating'
        assert repo.import_shorts([short], commit=True)[0]['action'] == 'skipped'
        chosen = BatchShort(id='new', title='New', concept='Hindi', profile='kahani', voice_id='hf_alpha')
        assert repo.import_shorts([chosen], commit=True)[0]['short']['voice_id'] == 'hf_alpha'
    finally:
        db.dispose()
