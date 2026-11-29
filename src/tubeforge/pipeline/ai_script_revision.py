"""Queue operator-requested revisions on the existing generation worker."""
import hashlib
import json
import shutil
from uuid import uuid4
from tubeforge.db.repositories import Artifact
from tubeforge.domain.contracts import ContentPackage, ContentRequest
from tubeforge.domain.states import JobState


def queue_ai_script_revision(runtime, parent_id, *, instruction, expected_checksum, actor, request_transform=lambda request: request):
    parent = runtime.jobs.get(parent_id)
    from tubeforge.pipeline.registry import is_kahani
    if is_kahani(parent.request):
        raise ValueError('Use the existing Kahani script review flow; this revision action is for standard scripts')
    if parent.state != JobState.SCRIPT_APPROVAL_REQUIRED or parent.claim_owner is not None:
        raise ValueError('AI revision requires an unclaimed pending script review')
    saved = runtime.artifacts.get(parent_id, JobState.CONTENT_GENERATING, 'content_package')
    if saved is None or saved.checksum_sha256 != expected_checksum:
        raise ValueError('script changed; reload before requesting revision')
    package = ContentPackage.model_validate(runtime.orchestrator._required_json(parent_id, JobState.CONTENT_GENERATING, 'content_package'))
    notes = tuple(note for note in package.request.notes if not note.startswith('Operator AI revision:'))
    data = package.request.model_dump(mode='json')
    data.update(operator_script='\n\n'.join(section.narration for section in package.script_sections),
        exact_script=False, review_mode='manual', notes=notes + ('Operator AI revision: ' + instruction.strip(),),
        script_revision_depth=parent.request.script_revision_depth + 1)
    request = ContentRequest.model_validate(data)
    fitted = request_transform(request)
    if fitted.sources != request.sources:
        raise ValueError('revision would trim the approved source packet; shorten the instruction or script')
    request = fitted
    job_id = uuid4().hex
    directory = runtime.orchestrator._artifact_path(job_id, 'effective_content_request.json').parent
    staged = []
    def stage(name, value):
        path = runtime.orchestrator._artifact_path(job_id, name + '.json')
        payload = json.dumps(value, sort_keys=True).encode()
        runtime.orchestrator._atomic_write(path, payload)
        staged.append(Artifact(job_id, JobState.CONTENT_GENERATING, name, str(path), hashlib.sha256(payload).hexdigest(),
            {'parent_job_id':parent_id, 'generator':'operator-ai-revision'}))
    try:
        stage('effective_content_request', request.model_dump(mode='json'))
        packet = runtime.orchestrator._load_json_artifact(parent_id, JobState.CONTENT_GENERATING, 'source_packet')
        if packet is not None:
            stage('source_packet', packet)
        stage('ai_revision_request', {'parent_job_id':parent_id, 'expected_checksum':expected_checksum, 'instruction':instruction, 'actor':actor})
        runtime.jobs.create_scene_revision(job_id, parent_id, request, tuple(staged), scene_id='script-revision',
            actor=actor, content_checksum=expected_checksum, ai_revision=True, expected_parent_checksum=expected_checksum)
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return job_id
