"""Cross-branch contract checks, enabled when Claude's caption consumer is present."""
from types import SimpleNamespace

import pytest

pytest.importorskip("tubeforge.pipeline.clip_caption_plan", reason="requires the caption consumer integration")

from test_clip_caption_contract import host, socket_call
from test_clip_edit_admission import admit, context, edit
from test_clip_revision_worker import revision_worker
from test_pipeline_orchestrator import fake_clip_quality, pipeline
from tubeforge import host_claude_runner as host_runner
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_caption_plan import caption_request, phrases_from_words
from tubeforge.providers.content.clip_caption_runner import ClipCaptionTransport


class WorkerStopped(BaseException):
    """Bypass normal provider-error handling, as process death would."""


@pytest.fixture
def wired_worker(revision_worker, host, monkeypatch):
    """Use the actual transport and host handler; replace only the paid CLI and media."""
    runner, worker, clips = revision_worker
    clips.transport = SimpleNamespace(socket_path="unused-fixture.sock", timeout_seconds=5)
    initialize = ClipCaptionTransport.__init__

    def initialize_socket_pair(self, *args, **kwargs):
        initialize(self, *args, **kwargs, call=socket_call)

    monkeypatch.setattr(ClipCaptionTransport, "__init__", initialize_socket_pair)
    calls = []

    def fake_cli(prompt, schema, *, model, label):
        host.check()
        host.record(usd=None, label=label)
        host.record(usd=.05, label="cost", calls=0)
        calls.append(prompt)
        return {"lines": [{"id": "p001", "text": "Fixture translation"}]}, {"total_cost_usd": .05}

    monkeypatch.setattr(host_runner, "call_claude", fake_cli)
    return runner, worker, clips, calls


def test_worker_recovers_host_success_before_its_own_checkpoint_at_exhausted_budget(
    context, wired_worker, host, monkeypatch
):
    runner, worker, clips, calls = wired_worker
    revision = admit(context, edit(caption_language="english", caption_source_language="hi"))
    checkpoint = runner._checkpoint_json

    def crash_before_worker_receipt(job_id, state, name, value, *args, **kwargs):
        if name == "caption_receipt":
            raise WorkerStopped("host replied; worker has not saved its receipt")
        return checkpoint(job_id, state, name, value, *args, **kwargs)

    monkeypatch.setattr(runner, "_checkpoint_json", crash_before_worker_receipt)
    with pytest.raises(WorkerStopped, match="worker has not saved"):
        worker.run_once()
    assert len(calls) == 1 and clips.rendered == 0
    assert runner._load_json_artifact(revision["id"], JobState.SOURCE_ANALYZING, "caption_receipt") is None

    # No headroom remains: recovery must fetch the prior result without another launch.
    host.record(usd=7.95, label="cost", calls=0)
    ledger_before = host.ledger.read_bytes()
    monkeypatch.setattr(runner, "_checkpoint_json", checkpoint)
    result = worker.run_once()
    assert result.state is JobState.FINAL_READY, result.failure_message
    receipt = runner._required_json(revision["id"], JobState.SOURCE_ANALYZING, "caption_receipt")
    assert receipt["lines"][0]["display_text"] == "Fixture translation"
    assert receipt["review_required"] is True
    assert len(calls) == 1 and clips.rendered == 1
    assert host.ledger.read_bytes() == ledger_before
    assert (context[3] / "source" / "final.mp4").read_bytes() == b"original selected final"


def test_worker_refuses_an_unresolved_host_attempt_without_render_or_cli(context, wired_worker):
    runner, worker, clips, calls = wired_worker
    value = edit(caption_language="english", caption_source_language="hi")
    phrases = phrases_from_words(clips.revision_transcript()["words"],
                                [(item.start_us, item.end_us) for item in value.ranges])
    request = caption_request(context[2], "hi", "english", phrases)
    store, runtime = host_runner.caption_receipt_context(request)

    def crash():
        raise SystemExit("unknown previous launch")

    with pytest.raises(SystemExit):
        store.execute(request, runtime, check=lambda: None, invoke=crash)
    admit(context, value)
    result = worker.run_once()
    assert result.state is JobState.FAILED_VALIDATION
    assert "unresolved" in result.failure_message
    assert clips.prepared == clips.rendered == 0 and calls == []
    assert store.inspect(request, runtime)["state"] == "unresolved"
