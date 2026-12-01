"""A reviewed Kahani package reaches existing draft preparation without standard-schema coercion."""
from datetime import UTC, datetime
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from tubeforge.core.config import DatabaseConfig
from tubeforge.db.models import Base, SocialAccountRecord, TopicRecord
from tubeforge.db.session import create_database
from tubeforge.pipeline.kahani_short import build_content_package
from tubeforge.pipeline.publication_crosspost import DayReviewCrosspost, reviewed_defaults
from tubeforge.rendering.kahani.schema import KahaniPlan


def kahani_package():
    plan = KahaniPlan.model_validate_json(Path('tests/fixtures/scripts/kahani_good.json').read_text())
    return build_content_package(plan, [{'source_id': 'source-one', 'title': 'Reviewed source', 'url': 'https://example.org/story'}])


def test_kahani_defaults_keep_reviewed_description_sources_and_disclosure():
    package = kahani_package()
    result = reviewed_defaults(package)
    assert result['description'] == package['metadata']['description']
    assert 'Retelling notes:' in result['description'] and 'https://example.org/story' in result['description']
    assert result['title'] in package['metadata']['title_options']
    assert result['tags'] == package['metadata']['tags']
    with pytest.raises(ValueError):
        reviewed_defaults({**package, 'kahani_plan': {}})


def test_approved_kahani_prepare_uses_existing_draft_service_and_checksum_fence(tmp_path):
    db = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path / 'handoff.db'}"))
    Base.metadata.create_all(db.engine)
    now = datetime.now(UTC)
    package = kahani_package()
    reviewed = {'available': True, 'qa_ok': True, 'state': 'approved', 'decision': 'approved',
                'reviewed_identity': 'exact-review', 'checksum': 'a' * 64, 'reviewed_checksums': {'final': 'a' * 64},
                'job_id': 'kahani-job', 'script': package}
    seen = []
    assets = SimpleNamespace(register_final=lambda job_id: SimpleNamespace(id='existing-asset', sha256='a' * 64))
    def create_draft(asset_id, destinations, **kwargs):
        seen.append((asset_id, destinations, kwargs))
        return SimpleNamespace(id='existing-draft')
    service = DayReviewCrosspost(db.session_factory, SimpleNamespace(_snapshot=lambda session, topic: reviewed),
                                assets, SimpleNamespace(create_draft=create_draft))
    try:
        with db.session_factory.begin() as session:
            session.add(TopicRecord(id='batch-episode', title='Kahani', options_json=json.dumps({'batch_plan': {
                'profile_id': 'mahabharat', 'profile_revision': 1, 'dispatch_mode': 'deadline',
                'publish_at': '2026-12-02T09:00:00+05:30', 'dispatch_lead_minutes': 30}}), created_at=now, updated_at=now))
            session.add(SocialAccountRecord(id='yt', platform='youtube', display_name='Channel', external_account_id='UC-one',
                auth_type='oauth', credential_ciphertext='fixture', status='connected', last_validated_at=now, created_at=now, updated_at=now))
        preview = service.preview('episode', 'exact-review')
        assert preview['youtube']['caption'] == package['metadata']['description']
        post = service.prepare('episode', 'exact-review', ['yt'])
        assert post.id == 'existing-draft'
        asset_id, destinations, options = seen[0]
        assert asset_id == 'existing-asset' and list(destinations) == ['yt']
        assert destinations['yt'] == preview['youtube']
        assert options['source_review_identity'] == 'exact-review'
        assert options['dispatch_preferences']['profile_id'] == 'mahabharat'
        assert options['dispatch_preferences']['mode'] == 'deadline'
        with pytest.raises(ValueError, match='exact Day-review'):
            service.prepare('episode', 'stale-review', ['yt'])
        assets.register_final = lambda job_id: SimpleNamespace(id='changed', sha256='b' * 64)
        with pytest.raises(ValueError, match='changed since Day review'):
            service.prepare('episode', 'exact-review', ['yt'])
        assert len(seen) == 1
    finally:
        db.dispose()
