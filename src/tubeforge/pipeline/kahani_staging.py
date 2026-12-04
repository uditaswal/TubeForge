"""Stage one Kahani render in an isolated directory and register it under the job lease."""
from __future__ import annotations

import json
import shutil
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Callable

from tubeforge.core.errors import ProviderValidationError
from tubeforge.db.repositories import Artifact
from tubeforge.domain.states import JobState

# All review files live together, so relative audio provenance remains resolvable.
_FILES = (
    (JobState.FINAL_RENDERING, 'final', 'final.mp4'),
    (JobState.CONTENT_GENERATING, 'content_package', 'content_package.json'),
    (JobState.FINAL_RENDERING, 'thumbnail', 'thumbnail.jpg'),
    (JobState.FINAL_RENDERING, 'kahani_audio_provenance', 'reference/mix/audio-provenance.json'),
    (JobState.FINAL_RENDERING, 'kahani_timeline', 'timeline.json'),
    (JobState.FINAL_RENDERING, 'kahani_quality_report', 'quality_report.json'),
)
_RECEIPT = 'kahani_render_receipt'


def stage_and_register(runner, job, *, worker_id: str, clock: Callable[[], datetime],
                       producer: Callable[[Path], None], cancelled: Callable[[], bool], plan_key: str = 'kahani_plan') -> Path:
    """Produce privately; publish all checkpoint records in one lease-fenced transaction.

    The caller is responsible for an ownership guard during producer execution and
    must run the final QA gate before transitioning the job to review.
    """
    plan_artifact = runner._required_artifact(job.id, JobState.CONTENT_GENERATING, 'kahani_plan')
    plan_receipt = runner._required_json(job.id, JobState.CONTENT_GENERATING, 'kahani_plan')
    source_artifact = runner._required_artifact(job.id, JobState.CONTENT_GENERATING, 'effective_content_request')
    effective = runner._required_json(job.id, JobState.CONTENT_GENERATING, 'effective_content_request')
    trusted_sources = effective.get('sources')
    if not isinstance(trusted_sources, list):
        raise ProviderValidationError('Kahani source checkpoint is invalid')
    existing = runner.artifacts.get(job.id, JobState.FINAL_RENDERING, _RECEIPT)
    if existing:
        receipt = runner._required_json(job.id, JobState.FINAL_RENDERING, _RECEIPT)
        if (receipt.get('plan_checksum') != plan_artifact.checksum_sha256
                or receipt.get('source_checksum') != source_artifact.checksum_sha256):
            raise ProviderValidationError('saved Kahani render has different plan inputs')
        for stage, name, filename in _FILES:
            artifact = runner._required_artifact(job.id, stage, name)
            if receipt.get('checksums', {}).get(name) != artifact.checksum_sha256:
                raise ProviderValidationError('saved Kahani render bundle changed')
            if Path(artifact.path) != Path(existing.path).parent / filename:
                raise ProviderValidationError('saved Kahani render bundle is incomplete')
        return Path(existing.path).parent
    reviewed_package = runner.artifacts.get(job.id, JobState.CONTENT_GENERATING, 'content_package')
    if reviewed_package and runner._valid_artifact(job.id, JobState.CONTENT_GENERATING, 'content_package') is None:
        raise ProviderValidationError('reviewed Kahani package is missing or changed')
    if any(runner.artifacts.get(job.id, stage, name) for stage, name, _ in _FILES if name != 'content_package'):
        raise ProviderValidationError('partial Kahani render bundle needs operator review')
    if cancelled():
        from tubeforge.rendering.shorts.encode import RenderCancelled
        raise RenderCancelled('cancelled before Kahani rendering')
    runner._ensure_ownership(force=True)
    root = runner._artifact_path(job.id, 'kahani-renders')
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix='attempt-', dir=root))
    registered = False
    try:
        producer(folder)
        if cancelled():
            from tubeforge.rendering.shorts.encode import RenderCancelled
            raise RenderCancelled('cancelled after Kahani rendering')
        files = []
        for stage, name, filename in _FILES:
            path = folder / filename
            if not path.is_file() or path.is_symlink() or not path.stat().st_size:
                raise ProviderValidationError(f'Kahani render is missing {filename}')
            files.append(Artifact(job.id, stage, name, str(path), runner._checksum(path), {'plan_checksum': plan_artifact.checksum_sha256}))
        if reviewed_package and next(item for item in files if item.name == 'content_package').checksum_sha256 != reviewed_package.checksum_sha256:
            raise ProviderValidationError('Kahani render package differs from the reviewed script')
        try:
            package = json.loads((folder / 'content_package.json').read_text(encoding='utf-8'))
            audio = json.loads((folder / 'reference/mix/audio-provenance.json').read_text(encoding='utf-8'))
            licenses = audio.get('audio_licenses')
            if (package.get(plan_key) != plan_receipt['plan']
                    or package.get('request', {}).get('sources') != trusted_sources
                    or not isinstance(licenses, list)
                    or not {'voice', 'music'}.issubset({item.get('asset') for item in licenses if isinstance(item, dict)})):
                raise ValueError('plan, sources or audio provenance does not match')
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ProviderValidationError('Kahani render provenance is invalid') from error
        receipt_path = folder / 'kahani_render_receipt.json'
        receipt_path.write_text(json.dumps({'plan_checksum': plan_artifact.checksum_sha256, 'source_checksum': source_artifact.checksum_sha256,
                                            'checksums': {item.name: item.checksum_sha256 for item in files}}, sort_keys=True), encoding='utf-8')
        files.append(Artifact(job.id, JobState.FINAL_RENDERING, _RECEIPT, str(receipt_path), runner._checksum(receipt_path), {}))
        runner._ensure_ownership(force=True)
        if not runner.artifacts.save_bundle_if_claimed(files, worker_id, now=clock()):
            from tubeforge.pipeline.orchestrator import PipelineOwnershipLost
            raise PipelineOwnershipLost('lease lost or cancellation requested before Kahani bundle registration')
        registered = True
        return folder
    finally:
        if not registered:
            shutil.rmtree(folder, ignore_errors=True)
