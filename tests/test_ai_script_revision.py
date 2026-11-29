import json
import pytest
from tubeforge.core.config import Settings, DatabaseConfig, AppConfig
from tubeforge.core.runtime import create_runtime
from tubeforge.db.models import Base, TopicRecord
from tubeforge.domain.states import JobState
from tubeforge.pipeline.ai_script_revision import queue_ai_script_revision
from test_publication_suggest import package


@pytest.fixture
def revision(tmp_path):
    settings = Settings(app=AppConfig(name='test', environment='test'), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 'revision.db'}"),
        pipeline={'voice':{'artifact_root':tmp_path / 'artifacts'}})
    runtime = create_runtime(settings)
    Base.metadata.create_all(runtime.database.engine)
    content = package()
    runtime.jobs.create('parent', content.request)
    runtime.jobs.update_state('parent', JobState.SCRIPT_APPROVAL_REQUIRED)
    artifact = runtime.orchestrator._replace_json('parent', JobState.CONTENT_GENERATING, 'content_package', content.model_dump(mode='json'))
    yield runtime, content, artifact
    runtime.database.dispose()


def test_revision_queues_existing_generation_without_approval_or_new_source_research(revision):
    runtime, content, artifact = revision
    child_id = queue_ai_script_revision(runtime, 'parent', instruction='Make the explanation clearer',
        expected_checksum=artifact.checksum_sha256, actor='operator')
    child = runtime.jobs.get(child_id)
    assert child.state == JobState.CONTENT_GENERATING
    assert child.request.script_owner == content.request.script_owner
    assert child.request.sources == content.request.sources
    assert child.request.operator_script == '\n\n'.join(s.narration for s in content.script_sections)
    assert child.request.script_revision_depth == 1 and child.request.review_mode == 'manual'
    assert runtime.jobs.get('parent').state == JobState.CANCELLED
    assert runtime.orchestrator._load_json_artifact(child_id, JobState.CONTENT_GENERATING, 'content_package') is None
    effective = runtime.orchestrator._load_json_artifact(child_id, JobState.CONTENT_GENERATING, 'effective_content_request')
    assert effective['notes'][-1].endswith('Make the explanation clearer')
    with pytest.raises(ValueError, match='pending script review'):
        queue_ai_script_revision(runtime, 'parent', instruction='Duplicate', expected_checksum=artifact.checksum_sha256, actor='operator')


def test_revision_refuses_stale_review_without_creating_child(revision):
    runtime, _, _ = revision
    with pytest.raises(ValueError, match='changed'):
        queue_ai_script_revision(runtime, 'parent', instruction='Rewrite', expected_checksum='0'*64, actor='operator')
    assert len(runtime.jobs.list_recent()) == 1


def test_revision_limit_override_reaches_queue_transaction(revision, monkeypatch):
    from types import SimpleNamespace
    from tubeforge.db.models import PipelineJobRecord
    runtime, _, artifact = revision
    with runtime.database.session_factory.begin() as session:
        record = session.get(PipelineJobRecord, 'parent')
        request = json.loads(record.request_json)
        request['script_revision_depth'] = 1
        record.request_json = json.dumps(request)
    monkeypatch.setattr('tubeforge.core.runtime_settings.shared', lambda: SimpleNamespace(value=lambda key, default: 1))
    with pytest.raises(ValueError, match='limit reached'):
        queue_ai_script_revision(runtime, 'parent', instruction='Rewrite', expected_checksum=artifact.checksum_sha256, actor='operator')
    assert len(runtime.jobs.list_recent()) == 1
    assert runtime.jobs.get('parent').state == JobState.SCRIPT_APPROVAL_REQUIRED


def test_existing_generation_stage_calls_writer_and_returns_to_script_review(revision):
    from types import SimpleNamespace
    runtime, content, artifact = revision
    child_id = queue_ai_script_revision(runtime, 'parent', instruction='Clarify the explanation',
        expected_checksum=artifact.checksum_sha256, actor='operator')
    seen=[]
    def generate(request):
        seen.append(request)
        return content.model_copy(update={'request':request})
    runtime.orchestrator.content = SimpleNamespace(generate_package=generate)
    runtime.orchestrator._run_stage(runtime.jobs.get(child_id))
    assert runtime.jobs.get(child_id).state == JobState.CONTENT_READY
    runtime.orchestrator._run_stage(runtime.jobs.get(child_id))
    assert runtime.jobs.get(child_id).state == JobState.SCRIPT_APPROVAL_REQUIRED
    assert len(seen) == 1 and seen[0].notes[-1].endswith('Clarify the explanation')
    assert runtime.orchestrator._required_json(child_id, JobState.CONTENT_GENERATING, 'content_package')['request']['script_revision_depth'] == 1


def test_kahani_revision_queues_same_pipeline_without_editing_approved_plan(revision):
    from pathlib import Path
    from tubeforge.db.models import PipelineJobRecord
    from tubeforge.domain.contracts import SourceReference
    from tubeforge.pipeline import registry
    from tubeforge.pipeline.kahani_short import build_content_package
    from tubeforge.rendering.kahani.schema import KahaniPlan
    runtime, _, _ = revision
    source=SourceReference(source_id='s1',url='https://example.org/rani',title='Retelling source',excerpt='Operator source for the story.')
    request=runtime.jobs.get('parent').request.model_copy(update={'prompt_version':registry.KAHANI_PROMPT,
        'language':'hi','voice_id':'hf_beta','sources':(source,)})
    with runtime.database.session_factory.begin() as session:
        session.get(PipelineJobRecord,'parent').request_json=request.model_dump_json()
    plan=KahaniPlan.model_validate_json(Path('tests/fixtures/scripts/kahani_good.json').read_text())
    package=build_content_package(plan,[source.model_dump(mode='json')])
    saved=runtime.orchestrator._replace_json('parent',JobState.CONTENT_GENERATING,'content_package',package)
    runtime.orchestrator._replace_json('parent',JobState.CONTENT_GENERATING,'kahani_source_policy',{'schema_version':1,'verified_sources_required':True})
    runtime.orchestrator._replace_json('parent',JobState.CONTENT_GENERATING,'effective_content_request',request.model_dump(mode='json'))
    child_id=queue_ai_script_revision(runtime,'parent',instruction='परिवार के संबंध सरल भाषा में समझाएँ',
        expected_checksum=saved.checksum_sha256,actor='operator')
    child=runtime.jobs.get(child_id)
    assert registry.for_request(child.request).key=='kahani' and child.request.language=='hi'
    assert child.request.voice_id=='hf_beta' and child.request.sources==(source,)
    assert child.request.operator_script=='\n\n'.join(scene.narration for scene in plan.scenes)
    assert child.request.exact_script is False and child.request.review_mode=='manual'
    assert runtime.orchestrator._required_json(child_id,JobState.CONTENT_GENERATING,'kahani_source_policy')['verified_sources_required'] is True
    assert runtime.orchestrator._required_json('parent',JobState.CONTENT_GENERATING,'content_package')==package
    assert runtime.artifacts.get(child_id,JobState.CONTENT_GENERATING,'kahani_plan') is None
    assert runtime.artifacts.get(child_id,JobState.CONTENT_GENERATING,'content_package') is None
