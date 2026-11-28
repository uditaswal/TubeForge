"""Exact-script mode: the operator's wording is final; the writer only plans visuals around it."""
import pytest
from pydantic import ValidationError

from tubeforge.core.errors import ProviderValidationError
from tubeforge.domain.contracts import ContentRequest, SourceReference


def _request(**extra):
    extra.setdefault("target_duration_seconds", 60)
    return ContentRequest(topic="T", angle="A", target_duration_seconds=extra.pop("target_duration_seconds"), language="en", audience="general", prompt_version="m6-content-v8",
                          aspect_ratio="9:16", script_owner="claude", sources=(SourceReference(source_id="s1", url="https://example.org/a", title="A", excerpt="Some page text."),), **extra)


SCRIPT = "First scene has exactly these words here.\n\nSecond scene keeps every word too, said plainly."


def test_exact_mode_needs_a_script_and_leaves_existing_identity_untouched():
    with pytest.raises(ValidationError, match="exact_script needs"):
        _request(exact_script=True)
    plain = _request(operator_script=SCRIPT)
    assert "exact_script" not in plain.model_dump(mode="json")            # default omitted: cache keys of existing jobs do not change
    exact = _request(operator_script=SCRIPT, exact_script=True)
    assert exact.model_dump(mode="json")["exact_script"] is True           # but exact vs assist is a different generation identity


def test_prompt_tells_the_writer_not_to_touch_a_word_only_in_exact_mode():
    from tubeforge.providers.content.prompts import operator_script_clause
    assert "EXACT" in operator_script_clause(_request(operator_script=SCRIPT, exact_script=True))
    assist = operator_script_clause(_request(operator_script=SCRIPT))
    assert "EXACT" not in assist and "keep its wording" in assist


def _package(narrations):
    return {"script_sections": [{"scene_id": f"s{i}", "narration": n} for i, n in enumerate(narrations)],
            "reference_short": {"scenes": [{"scene_id": f"s{i}", "vo": n, "template": "flow"} for i, n in enumerate(narrations)]}}


def test_apply_exact_script_forces_the_operators_blocks_and_drops_the_writers_copy():
    from tubeforge.providers.content.exact_script import apply_exact_script
    request = _request(operator_script=SCRIPT, exact_script=True)
    forced = apply_exact_script(_package(["rewritten one", "rewritten two"]), request)
    assert [s["narration"] for s in forced["script_sections"]] == SCRIPT.split("\n\n")
    assert all("vo" not in scene for scene in forced["reference_short"]["scenes"])     # the binder rebuilds speech from the sections
    assert forced["script_sections"][0]["scene_id"] == "s0"


def test_apply_exact_script_refuses_a_plan_with_a_different_number_of_scenes_and_says_how_to_fix_it():
    from tubeforge.providers.content.exact_script import apply_exact_script
    with pytest.raises(ProviderValidationError, match="your script has 2 scenes .* the plan has 3"):
        apply_exact_script(_package(["a", "b", "c"]), _request(operator_script=SCRIPT, exact_script=True))


def test_binding_keeps_the_exact_wording_even_when_the_writer_changed_it():
    from tubeforge.providers.content.output import bind_reference_output
    from tubeforge.providers.content.exact_script import apply_exact_script
    request = _request(operator_script="Mix up your problem types, instead of drilling one kind of problem.\n\nThen rehearse out loud, because it's stressful.", exact_script=True)
    package = _package(["The writer reworded this line completely.", "And this one too, sadly."])
    package["metadata"] = {"title_options": ["T"]}
    bound = bind_reference_output(apply_exact_script(package, request), request)
    assert [scene["vo"] for scene in bound["reference_short"]["scenes"]] == [
        "Mix up your problem types, instead of drilling one kind of problem.", "Then rehearse out loud, because it's stressful."]


def test_writing_checks_are_skipped_for_exact_scripts_but_not_for_assisted_ones():
    from types import SimpleNamespace
    from test_script_craft import package as craft_package, YOU
    from tubeforge.providers.content.prompts import validate_video_package
    four_numbers = "Two seven five hundred of them were checked, then three hundred more were counted again."   # 5 spoken numbers in one scene
    pkg = craft_package(scenes={1: {"vo": four_numbers, "caption": four_numbers}})
    pkg.scene_plans, pkg.script_sections = [], [SimpleNamespace(narration=scene.vo) for scene in pkg.reference_short.scenes]
    for exact, must_raise in ((False, True), (True, False)):
        request = SimpleNamespace(exact_script=exact, target_duration_seconds=60)
        try:
            validate_video_package(pkg, request, provider_name="Claude")
            raised = None
        except ProviderValidationError as error:
            raised = str(error)
        if must_raise:
            assert raised and ("numbers" in raised or "hook" in raised.lower() or "craft" in raised), raised
        else:
            assert raised is None or ("numbers" not in raised and "craft needs repair" not in raised), raised


def test_batch_yaml_script_mode_exact_needs_a_script():
    from tubeforge.batch_plans import parse_batch
    base = "## A\n\n```yaml\nid: a-1\ntitle: T\nconcept: C\nbeats:\n  - {t: 0, point: Hook}\n%s\n```\n"
    ok = parse_batch(base % "script_mode: exact\nscript: |\n  One two three four five six seven eight.")
    assert not ok.errors and ok.shorts[0].script_mode == "exact"
    bad = parse_batch(base % "script_mode: exact")
    # Not refused any more: without a script there is nothing to use word for word, so the writer assists and the plan says so.
    assert not bad.errors and bad.shorts[0].script_mode is None and any("needs a script" in w.message for w in bad.warnings)
    assert parse_batch(base % "narration: Plain assisted text.").shorts[0].script_mode is None      # unset: the import choice, then Settings


def _settings(tmp_path):
    from tubeforge.core.config import AppConfig, AuthConfig, DatabaseConfig, Settings
    return Settings(app=AppConfig(name="t", environment="test"), database=DatabaseConfig(url=f"sqlite:///{tmp_path / 's.db'}"), auth=AuthConfig(enabled=True))


def test_exact_mode_works_for_either_writer_and_settings_can_default_it_on(tmp_path, monkeypatch):
    from tubeforge.api.app import VideoBriefRequest, _video_request
    from tubeforge.core import runtime_settings as rs
    settings = _settings(tmp_path)
    store = rs.RuntimeSettings(tmp_path / "rs.json")
    monkeypatch.setattr(rs, "_shared", store)
    brief = dict(title="T", notes=["n"], operator_script=SCRIPT)
    assert _video_request(VideoBriefRequest(**brief, exact_script=True, script_owner="codex"), settings).exact_script is True      # Codex too
    assert _video_request(VideoBriefRequest(**brief), settings).exact_script is False                                        # default stays assisted
    store.update("script.exact_by_default", True, "operator", settings)
    assert _video_request(VideoBriefRequest(**brief), settings).exact_script is True                                         # Settings default
    assert _video_request(VideoBriefRequest(**brief, exact_script=False), settings).exact_script is False                    # explicit assist wins
    assert _video_request(VideoBriefRequest(title="T", notes=["n"], exact_script=True), settings).exact_script is False       # no script: nothing to be exact about


def test_exact_request_fits_the_script_and_records_what_it_adapted(tmp_path, monkeypatch):
    from tubeforge.api.app import VideoBriefRequest, _video_request
    from tubeforge.core import runtime_settings as rs
    monkeypatch.setattr(rs, "_shared", rs.RuntimeSettings(tmp_path / "rs.json"))
    twelve = "Twelve plain words fill this line so counting stays really very easy."
    request = _video_request(VideoBriefRequest(title="T", notes=["n"], operator_script="\n\n".join([twelve] * 20), exact_script=True, duration_seconds=60), _settings(tmp_path))
    assert request.target_duration_seconds > 60 and request.operator_script.count(twelve) == 20     # longer video, nothing dropped
    assert any("Video length set to" in note for note in request.script_fit_notes)
    fits = "\n\n".join([twelve] * 10)         # 120 words in 12-word scenes: fits a 60 second video as written
    untouched = _video_request(VideoBriefRequest(title="T", notes=["n"], operator_script=fits, exact_script=True), _settings(tmp_path))
    assert untouched.script_fit_notes == () and "script_fit_notes" not in untouched.model_dump(mode="json")


def _host_with(operations, tmp_path):
    import json as _json
    from tubeforge.core.config import CodexProviderConfig, DatabaseConfig
    from tubeforge.db.models import Base
    from tubeforge.db.repositories import GenerationCacheRepository
    from tubeforge.db.session import create_database
    from tubeforge.providers.content.host_runner import HostRunnerContentProvider
    from tubeforge.providers.content.host_runner_protocol import HostRunnerResponse, HostRunnerSuccess
    database = create_database(DatabaseConfig(url=f"sqlite:///{tmp_path}/cache.db"))
    Base.metadata.create_all(database.engine)
    seen = []

    def transport(_path, payload, _timeout):
        data = _json.loads(payload)
        seen.append(data)
        result = HostRunnerSuccess(package={}, provenance={"operations": operations, "resource_hashes": {}})
        return HostRunnerResponse(ok=True, result=result).model_dump_json().encode()

    return HostRunnerContentProvider(CodexProviderConfig(), GenerationCacheRepository(database.session_factory), transport=transport), seen, database


def test_an_older_host_runner_is_refused_for_exact_scripts_with_a_clear_message_and_no_attempt_used(tmp_path):
    provider, seen, database = _host_with(["ResearchSourcesV1"], tmp_path)          # the installed Codex wheel before this update
    request = _request(operator_script=SCRIPT, exact_script=True).model_copy(update={"script_owner": "codex"})
    with pytest.raises(ProviderValidationError, match="does not support exact scripts yet.*codex-runner-runtime"):
        provider.generate_package(request)
    assert len(seen) == 1 and "exact_script" not in seen[0]["request"] and "operator_script" not in seen[0]["request"]   # the probe never sends the new fields
    database.dispose()


def test_an_updated_host_runner_passes_the_exact_script_capability_check(tmp_path):
    provider, seen, database = _host_with(["ResearchSourcesV1", "ExactScriptV1"], tmp_path)
    provider._require_exact_support(_request(operator_script=SCRIPT, exact_script=True).model_copy(update={"script_owner": "codex"}))
    assert len(seen) == 1
    database.dispose()


def test_prompt_asks_for_one_scene_per_block_even_above_the_profile_range():
    # 27 Nov: a 20-block script for a 90 s Short was rejected twice because the prompt also asked for 16-19 scenes and a
    # loop ending that forbids a follow request, so the writer returned 18 scenes and dropped the closing lines.
    from tubeforge.providers.content.prompts import build_content_prompt, reference_word_budget
    blocks = "\n\n".join(f"Scene number {i} keeps all of these eight words." for i in range(20))
    request = _request(operator_script=blocks, exact_script=True, target_duration_seconds=90)
    assert 20 > reference_word_budget(90)["scenes_high"]
    prompt = build_content_prompt(request, template_version="m6-content-v8", max_chars=200_000)
    assert "Create exactly 20 ordered script_sections" in prompt
    assert "does not apply: the number of blocks is the number of scenes" in prompt
    assert "keep the operator's closing words" in prompt


def test_assist_mode_keeps_the_profile_scene_range():
    from tubeforge.providers.content.prompts import build_content_prompt, reference_word_budget
    budget = reference_word_budget(90)
    request = _request(operator_script="One two three four five six seven eight.", target_duration_seconds=90)
    prompt = build_content_prompt(request, template_version="m6-content-v8", max_chars=200_000)
    assert f"Create {budget['scenes_low']}–{budget['scenes_high']} ordered script_sections" in prompt


def test_closing_ask_is_the_spoken_follow_or_comment_phrase():
    from tubeforge.providers.content.exact_script import closing_ask
    assert closing_ask("Install one this week, then follow for more tools that make notes smarter.") == "follow for more tools that make notes smarter"
    assert closing_ask("Which plugin will you install first? Comment your pick below.") == "Comment your pick below"
    assert closing_ask("Nothing to ask of anyone here.") is None
    assert len(closing_ask("Follow for more tools that make your notes smarter and simpler every day.")) <= 48


def test_a_cta_headline_the_writer_got_wrong_is_taken_from_the_operators_closing_words():
    # 28 Nov: the writer kept the operator's closing line but headlined its cta scene 'Install one this week', which the
    # CTA rule rejects (the headline must be the follow/comment ask spoken in the narration), twice.
    from tubeforge.providers.content.exact_script import apply_exact_script
    request = _request(operator_script="First scene has exactly these words here.\n\nThen follow for more tools that make notes smarter.", exact_script=True)
    package = _package(["x", "y"])
    package["reference_short"]["scenes"][1].update(template="cta", headline="Install one this week")
    fitted = apply_exact_script(package, request)
    assert fitted["reference_short"]["scenes"][1]["headline"] == "follow for more tools that make notes smarter"
    assert fitted["reference_short"]["scenes"][0].get("headline") is None          # only the closing cta scene is touched


def test_a_loop_closing_scene_is_left_alone():
    from tubeforge.providers.content.exact_script import apply_exact_script
    request = _request(operator_script="First scene has exactly these words here.\n\nSecond scene keeps every word too, said plainly.", exact_script=True)
    package = _package(["x", "y"])
    package["reference_short"]["scenes"][1].update(template="loop", headline="Keep this")
    assert apply_exact_script(package, request)["reference_short"]["scenes"][1]["headline"] == "Keep this"
