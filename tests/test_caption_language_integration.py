"""Caption language in the revision workflow: contract, identity, phrase plan, durable receipt and render inputs (fake model)."""
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from tubeforge.domain.clip_captions import CaptionDisplayLine, ClipCaptionOutput, bind_caption_output
from tubeforge.domain.clip_edits import ClipEdit
from tubeforge.domain.states import JobState
from tubeforge.pipeline.clip_caption_plan import display_words, phrases_from_words
from tubeforge.pipeline.orchestrator import PipelineInterrupted
from tubeforge.providers.content import clip_caption_runner as runner_module
from tubeforge.providers.content.clip_runner import RunnerBudgetError

from test_clip_edit_admission import admit, context, edit  # noqa: F401
from test_clip_revision_worker import revision_worker  # noqa: F401
from test_pipeline_orchestrator import fake_clip_quality, pipeline  # noqa: F401


def words(*items):
    return [{"text": t, "start": a, "end": b} for t, a, b in items]


# ---- phrase plan ---------------------------------------------------------------------------------------------------------------

def test_phrases_follow_pauses_sentences_and_map_ranges_onto_the_output_timeline():
    saved = words(("one", 10_000, 10_400), ("two.", 10_500, 10_900), ("three", 11_000, 11_300), ("four", 12_500, 12_800),
                  ("five", 20_000, 20_400))
    phrases = phrases_from_words(saved, [(10_000_000, 13_000_000), (20_000_000, 21_000_000)])
    assert [(p.text, p.start_us, p.end_us) for p in phrases] == [
        ("one two.", 0, 900_000), ("three", 1_000_000, 1_300_000), ("four", 2_500_000, 2_800_000), ("five", 3_000_000, 3_400_000)]
    assert [p.id for p in phrases] == ["p001", "p002", "p003", "p004"]


def test_a_word_cut_by_the_range_boundary_is_dropped_and_an_uncovered_edit_is_refused():
    saved = words(("keep", 10_100, 10_500), ("cut", 10_900, 11_400))
    assert [p.text for p in phrases_from_words(saved, [(10_000_000, 11_000_000)])] == ["keep"]
    with pytest.raises(ValueError, match="nothing to caption"):
        phrases_from_words(saved, [(50_000_000, 51_000_000)])


def test_display_words_keep_the_phrase_interval_and_never_invent_inner_timing():
    receipt = {"lines": [{"id": "p001", "display_text": " ".join(f"w{i}" for i in range(10)), "start_us": 1_000_000, "end_us": 5_000_000},
                         {"id": "p002", "display_text": "next line", "start_us": 5_500_000, "end_us": 7_000_000}]}
    shown = display_words(receipt)
    assert [(w["start"], w["end"]) for w in shown[:10]] == [(1.0, 5.0)] * 10 and {(w["start"], w["end"]) for w in shown[10:]} == {(5.5, 7.0)}


def test_an_unreadable_adapted_line_is_refused_not_squeezed():
    from tubeforge.pipeline.clip_caption_plan import UnreadableCaption
    long_text = " ".join(["word"] * 40)
    with pytest.raises(UnreadableCaption, match="too long to read"):
        display_words({"lines": [{"id": "p001", "display_text": long_text, "start_us": 0, "end_us": 6_000_000}]})
    with pytest.raises(UnreadableCaption):                                       # readable length but far too fast for its interval
        display_words({"lines": [{"id": "p001", "display_text": "x" * 100, "start_us": 0, "end_us": 1_000_000}]})


# ---- contract and identity ---------------------------------------------------------------------------------------------------------

def test_defaults_serialize_unchanged_and_languages_validate():
    assert "caption_language" not in edit().model_dump(mode="json")
    value = edit(caption_language="english", caption_source_language="hi")
    assert value.model_dump(mode="json")["caption_source_language"] == "hi"
    for bad in (dict(caption_language="romanized", caption_source_language="en"), dict(caption_language="english"),
                dict(caption_source_language="hi"), dict(caption_language="english", caption_source_language="hi", captions=False)):
        with pytest.raises(ValidationError):
            edit(**bad)


def test_language_is_part_of_revision_identity(context):
    from datetime import timedelta
    service, now = context[1], context[-1]
    first = admit(context, edit(caption_language="english", caption_source_language="hi"))
    assert admit(context, edit(caption_language="english", caption_source_language="hi"))["id"] == first["id"]
    service.cancel_pending(first["id"], actor="operator")
    now[0] += timedelta(hours=1)
    assert admit(context, edit(caption_language="romanized", caption_source_language="hi"))["id"] != first["id"]


# ---- worker: durable receipt, one request, reuse on resume -----------------------------------------------------------------------------

@pytest.fixture
def fake_transform(monkeypatch):
    calls = []

    real = runner_module.ClipCaptionTransport.transform

    async def transform(self, request):
        if not request.requires_model:
            return await real(self, request)  # passthrough is free and local; only the model path is faked
        calls.append(request)
        lines = tuple(CaptionDisplayLine(id=p.id, text=f"latin line {i}") for i, p in enumerate(request.phrases))
        return SimpleNamespace(package=bind_caption_output(request, ClipCaptionOutput(lines=lines)))
    monkeypatch.setattr(runner_module.ClipCaptionTransport, "transform", transform)
    return calls


def worker_with_render_capture(revision_worker):
    runner, worker, clips = revision_worker
    clips.transport = SimpleNamespace(socket_path="/tmp/none.sock", timeout_seconds=5)
    seen = []
    original = clips.render_revision

    def capture(jid, work, params, analysis, **kwargs):
        seen.append(kwargs["segment"])
        return original(jid, work, params, analysis, **kwargs)
    clips.render_revision = capture
    return runner, worker, clips, seen


def test_adapted_captions_are_requested_once_cached_and_reach_the_renderer(context, revision_worker, fake_transform):
    runner, worker, clips, seen = worker_with_render_capture(revision_worker)
    first = admit(context, edit(caption_language="romanized", caption_source_language="hi"))
    with pytest.raises(PipelineInterrupted):
        worker.run_once(interrupt_after=JobState.CLIP_RENDERING)
    assert len(fake_transform) == 1
    assert worker.run_once().state is JobState.FINAL_READY
    assert len(fake_transform) == 1                                            # resume reuses the cached receipt
    segment = seen[0]
    assert segment["caption_language"] == "romanized" and segment["caption_words"][0]["text"] == "latin"
    receipt = runner._required_json(first["id"], JobState.SOURCE_ANALYZING, "caption_receipt")
    assert segment["caption_receipt"] == receipt["request_identity"] and receipt["review_required"] is True and receipt["contract"] == "clip-captions-v1"


def test_english_speech_needs_no_model_and_original_edits_carry_no_caption_fields(context, revision_worker, fake_transform):
    runner, worker, clips, seen = worker_with_render_capture(revision_worker)
    clips.transport = None                                                     # no runner configured at all
    admit(context, edit(caption_language="english", caption_source_language="en"))
    done = worker.run_once()
    assert done.state is JobState.FINAL_READY, runner.jobs.get(done.id).failure_message
    assert fake_transform == []
    assert seen[0]["caption_words"][0]["text"] == "word" and "caption_language" in seen[0]
    context[-1][0] += __import__("datetime").timedelta(hours=1)
    admit(context, edit(hook_title="plain"))
    assert worker.run_once().state is JobState.FINAL_READY
    assert "caption_words" not in seen[1] and "caption_language" not in seen[1]


def test_missing_runner_or_exhausted_allowance_fails_visibly_without_a_retry(context, revision_worker, fake_transform, monkeypatch):
    runner, worker, clips, seen = worker_with_render_capture(revision_worker)
    clips.transport = None
    first = admit(context, edit(caption_language="romanized", caption_source_language="ar"))
    result = worker.run_once()
    assert result.state is JobState.FAILED_VALIDATION and "needs the Claude runner" in (runner.jobs.get(first["id"]) and runner.jobs.get(first["id"]).failure_message or "") and seen == []


def test_exhausted_allowance_old_runner_and_unreadable_text_each_fail_visibly_without_a_render(context, revision_worker, monkeypatch):
    from datetime import timedelta
    from tubeforge.providers.content.clip_runner import RunnerError
    runner, worker, clips, seen = worker_with_render_capture(revision_worker)
    outcomes = iter([RunnerBudgetError("Caption transformation refused by the shared clip allowance: used up"),
                     RunnerError("The host runner lacks caption transformation support; install the matching runner and restart it."), "long"])

    async def transform(self, request):
        outcome = next(outcomes)
        if isinstance(outcome, Exception):
            raise outcome
        lines = tuple(CaptionDisplayLine(id=p.id, text=" ".join(["latin"] * 40)) for p in request.phrases)
        return SimpleNamespace(package=bind_caption_output(request, ClipCaptionOutput(lines=lines)))
    monkeypatch.setattr(runner_module.ClipCaptionTransport, "transform", transform)
    for expected in ("allowance", "lacks caption transformation support", "too long to read"):
        first = admit(context, edit(caption_language="romanized", caption_source_language="hi", hook_title=expected))
        done = worker.run_once()
        message = runner.jobs.get(first["id"]).failure_message or ""
        assert done.state is JobState.FAILED_VALIDATION and expected in message, (expected, message)
        assert seen == []                                                       # nothing was rendered, no automatic retry
        context[-1][0] += timedelta(hours=1)
