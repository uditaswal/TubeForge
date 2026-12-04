"""Worker-side client for the sole typed TubeForge host Codex operation."""

from __future__ import annotations

import socket
from datetime import UTC, datetime
from typing import Callable

from tubeforge.core.app_logging import redact
from tubeforge.core.config import CodexProviderConfig
from tubeforge.core.errors import InsufficientSourcesError, ProviderAuthenticationError, ProviderValidationError, RetryableProviderError, ProviderCancellation
from tubeforge.db.repositories import CachedGeneration, GenerationCacheRepository, GenerationExhausted
from tubeforge.domain.contracts import ClaimReviewStatus, ConfidenceLevel, ContentPackage, ContentRequest, generation_request_content
from tubeforge.providers.content.host_runner_protocol import GenerateShortsScriptRequest, HostRunnerResponse, encode_request
from tubeforge.providers.content.routing_errors import RunnerFallbackFailure
from tubeforge.providers.content.prompts import build_content_prompt, normalize_content_request, validate_video_package


Transport = Callable[[str, bytes, int], bytes]


class HostRunnerContentProvider:
    provider_name = "host-codex-runner"
    script_owner = "codex"

    def __init__(self, config: CodexProviderConfig, cache: GenerationCacheRepository, *, transport: Transport | None = None, clock: Callable[[], datetime] | None = None) -> None:
        self.config, self.cache = config, cache
        self._transport = transport or _request
        self._clock = clock or (lambda: datetime.now(UTC))
        self.last_provenance: dict[str, object] | None = None
        self.last_usage: dict[str, object] | None = None

    def _call(self, *args):
        try:
            return self._transport(*args)
        except (FileNotFoundError, ConnectionRefusedError) as error:
            raise RunnerFallbackFailure("runner_unavailable", "Script runner is unavailable", invocation_started=False) from error
        except TimeoutError as error:
            raise RetryableProviderError("Script runner timed out; automatic fallback is unsafe") from error

    def _require_reference_preflight(self, request: ContentRequest, readiness: HostRunnerSuccess) -> None:
        """Do not spend an invocation against a stale v8 prompt, schema or binder."""
        if request.prompt_version != "m6-content-v8":
            return
        import hashlib
        import json
        from tubeforge.host_codex_runner import codex_output_schema
        from tubeforge.providers.content.output import REFERENCE_OUTPUT_CONTRACT_VERSION
        from tubeforge.providers.content.prompts import prompt_evidence
        schema = codex_output_schema(envelope=True, reference=True, keep_lengths=self.script_owner == "claude")
        expected_schema = hashlib.sha256(json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        prompt = build_content_prompt(request, template_version=request.prompt_version, max_chars=self._max_prompt_chars())
        evidence = readiness.provenance
        if (evidence.get("reference_contract_version") != REFERENCE_OUTPUT_CONTRACT_VERSION
                or evidence.get("reference_schema_sha256") != expected_schema
                or evidence.get("prompt_sha256") != prompt_evidence(prompt)["prompt_sha256"]):
            raise ProviderValidationError("Host reference output contract differs from worker; redeploy host wheel")

    def research_sources(self, request: ContentRequest) -> dict:
        """Typed research operation; no narration cache or approval mutation."""
        self._require_owner(request)
        host_request = generation_request_content(request)
        # Research has its own standard preflight; the Kahani writer preflight
        # requires excerpts that do not exist until research has completed.
        from tubeforge.providers.content.youtube_skills import KAHANI_PROFILE, SKILL_TEMPLATE
        profile_writer = request.prompt_version in {KAHANI_PROFILE, "m6-content-illustrated-v1"}
        preflight_request = host_request.model_copy(update={"prompt_version": SKILL_TEMPLATE}) if profile_writer else host_request
        payloads = {
            "PreflightContentV1": encode_request(GenerateShortsScriptRequest(operation="PreflightContentV1", request=preflight_request)),
            "ResearchSourcesV1": encode_request(GenerateShortsScriptRequest(operation="ResearchSourcesV1", request=host_request)),
        }
        def call(operation):
            response = HostRunnerResponse.model_validate_json(self._call(str(self.config.socket_path), payloads[operation], self.config.socket_timeout_seconds))
            if not response.ok or response.result is None:
                self._runner_failure(response)
            return response.result
        readiness = call("PreflightContentV1")
        if profile_writer:
            from tubeforge.providers.content.prompts import prompt_evidence
            from tubeforge.providers.content.youtube_skills import preflight
            expected_prompt = build_content_prompt(preflight_request, template_version=SKILL_TEMPLATE,
                                                   max_chars=self._max_prompt_chars())
            if (readiness.provenance.get("resource_hashes") != preflight(template_version=SKILL_TEMPLATE)
                    or readiness.provenance.get("prompt_sha256") != prompt_evidence(expected_prompt)["prompt_sha256"]):
                raise ProviderValidationError("Host research preflight differs from worker; redeploy the host wheel")
        self._require_reference_preflight(request, readiness)
        if "ResearchSourcesV1" not in readiness.provenance.get("operations", []):
            raise ProviderValidationError("Host runner needs the research update installed before topic research can run")
        return call("ResearchSourcesV1").model_dump(mode="json")

    def _require_owner(self, request: ContentRequest) -> None:
        if request.script_owner != self.script_owner:
            raise ProviderValidationError(f"this job's script owner is {request.script_owner!r}, which is not enabled here")

    def cached_package(self, request: ContentRequest):
        """Validate accepted local evidence without contacting a cancelled runner."""
        self._require_owner(request)
        cached = self.cache.accepted(request, self.provider_name, self.config.model, request.prompt_version)
        if cached is None:
            return None
        from tubeforge.providers.content.youtube_skills import SKILL_TEMPLATES, preflight
        if request.prompt_version in SKILL_TEMPLATES and cached.provenance.get("youtube_skills", {}).get("resource_hashes") != preflight(template_version=request.prompt_version):
            raise ProviderValidationError("Cached generation uses different skill resources; operator must review a new prompt version")
        package = self._validate(cached.package, request)
        self.last_provenance, self.last_usage = cached.provenance, cached.usage
        return package

    def _runner_failure(self, response):
        failure = response.failure
        code = failure.code if failure else "invalid_output"
        message = redact(failure.message) if failure else "host runner returned an invalid response"
        if code in {"quota_exhausted", "runner_unavailable"}:
            raise RunnerFallbackFailure(code, message, invocation_started=failure.invocation_started,
                                        usage=response.result.usage if response.result else {})
        if code == "insufficient_sources":
            raise InsufficientSourcesError(message)
        if code == "timeout":
            raise RetryableProviderError(message)
        if code in {"unavailable", "authentication_failed"}:
            raise ProviderAuthenticationError(message)
        raise ProviderValidationError(message)

    def cached_kahani(self, request: ContentRequest, *, verified_sources_required: bool = True,
                       next_part_queued: bool = False):
        """Read an accepted Kahani plan without starting or contacting a runner."""
        from tubeforge.providers.content.kahani_client import KahaniHostClient
        return KahaniHostClient(self).cached(request, verified_sources_required=verified_sources_required,
                                             next_part_queued=next_part_queued)

    def generate_kahani(self, request: ContentRequest, *, verified_sources_required: bool = True,
                        next_part_queued: bool = False):
        """Generate a validated Kahani plan through the same owner and attempt fences."""
        from tubeforge.providers.content.kahani_client import KahaniHostClient
        return KahaniHostClient(self).generate(request, verified_sources_required=verified_sources_required,
                                                next_part_queued=next_part_queued)

    def cached_illustrated(self, request: ContentRequest, *, verified_sources_required: bool = True,
                           next_part_queued: bool = False):
        """Read an accepted Illustrated plan without starting or contacting a runner."""
        from tubeforge.providers.content.illustrated_client import IllustratedHostClient
        return IllustratedHostClient(self).cached(request, verified_sources_required=verified_sources_required,
                                                  next_part_queued=next_part_queued)

    def generate_illustrated(self, request: ContentRequest, *, verified_sources_required: bool = True,
                             next_part_queued: bool = False):
        """Generate a validated Illustrated plan through the same owner and attempt fences."""
        from tubeforge.providers.content.illustrated_client import IllustratedHostClient
        return IllustratedHostClient(self).generate(request, verified_sources_required=verified_sources_required,
                                                    next_part_queued=next_part_queued)

    def generate_package(self, request: ContentRequest) -> ContentPackage:
        self._require_owner(request)
        self.last_provenance = self.last_usage = None
        accepted = self.cached_package(request)
        if accepted is not None:
            return accepted
        host_request = generation_request_content(request)
        generation_payload = encode_request(GenerateShortsScriptRequest(request=host_request))
        preflight_payload = encode_request(GenerateShortsScriptRequest(operation="PreflightContentV1", request=host_request))
        # Reject an unsupported prompt before reserving or charging a model call.
        try:
            prompt = build_content_prompt(request, template_version=request.prompt_version, max_chars=self._max_prompt_chars())
        except ValueError as error:  # an oversized request is a brief problem, not a transient failure to retry
            if "max_prompt_chars" not in str(error):
                raise
            raise ProviderValidationError(f"the brief and source excerpts are too large for one script prompt: {error}") from error
        if request.exact_script:
            self._require_exact_support(request)
        from tubeforge.providers.content.youtube_skills import SKILL_TEMPLATE, SKILL_TEMPLATES, preflight
        from tubeforge.providers.content.prompts import CONTENT_ENVELOPE_TEMPLATES
        if request.prompt_version in SKILL_TEMPLATES:
            hashes = preflight(template_version=request.prompt_version)
            try:
                readiness = HostRunnerResponse.model_validate_json(self._call(str(self.config.socket_path), preflight_payload, self.config.socket_timeout_seconds))
            except (RetryableProviderError, ProviderCancellation):
                raise
            except OSError as error:
                # The runner socket is down or restarting (connection refused, missing socket, timeout): wait and retry, don't fail the job.
                raise RetryableProviderError(f"Script runner is not reachable ({error}); retrying automatically") from error
            except Exception as error:
                raise ProviderValidationError(f"Host skill preflight failed before invocation: {error}") from error
            if not readiness.ok or readiness.result is None or readiness.result.provenance.get("resource_hashes") != hashes:
                if readiness.failure:
                    self._runner_failure(readiness)
                raise ProviderValidationError("Host skill resources differ from worker; redeploy host wheel")
            if request.prompt_version in {SKILL_TEMPLATE, "m6-content-v8"}:
                from tubeforge.providers.content.prompts import prompt_evidence
                if readiness.result.provenance.get("prompt_sha256") != prompt_evidence(prompt)["prompt_sha256"]:
                    raise ProviderValidationError("Host skill preflight failed before invocation: assembled prompt differs; redeploy host wheel")
            self._require_reference_preflight(request, readiness.result)
            if request.prompt_version in CONTENT_ENVELOPE_TEMPLATES:
                from tubeforge.providers.content.output import require_source_excerpts
                require_source_excerpts(request)
        now = self._now()
        cached = self.cache.reserve_or_get(request, self.provider_name, self.config.model, request.prompt_version, now=now, reservation_seconds=self.config.reservation_seconds)
        if isinstance(cached, CachedGeneration):
            if request.prompt_version in SKILL_TEMPLATES and cached.provenance.get("youtube_skills", {}).get("resource_hashes") != hashes:
                raise ProviderValidationError("Cached generation uses different skill resources; operator must review a new prompt version")
            package = self._validate(cached.package, request)
            self.last_provenance, self.last_usage = cached.provenance, cached.usage
            return package
        if isinstance(cached, GenerationExhausted):
            raise ProviderValidationError("TubeForge's two-attempt limit for this exact source packet is exhausted; operator review is required")
        if cached is None:
            raise RetryableProviderError("Codex generation is already reserved; retry after the reservation expires")
        if not self.cache.consume_invocation(cached, maximum=self.config.invocation_limit, now=now):
            self.cache.release_after_invocation_failure(cached, maximum=0, failure={"message": "shared source-packet allowance exhausted"}, now=self._now())
            raise ProviderValidationError("TubeForge's two-attempt limit for this exact source packet is exhausted; operator review is required")
        response = None
        failure_code = None
        try:
            response = HostRunnerResponse.model_validate_json(self._call(str(self.config.socket_path), generation_payload, self.config.socket_timeout_seconds))
            if not response.ok or response.failure:
                failure_code = response.failure.code if response.failure else "invalid_output"
                self._runner_failure(response)
            if response.result is None:
                raise ProviderValidationError("host runner omitted its result")
            package = self._validate(response.result.package, request)
            provenance = dict(response.result.provenance)
            provenance.update({"cache_key": cached.cache_key, "provider": self.provider_name, "prompt_version": request.prompt_version})
            usage = dict(response.result.usage)
            if not self.cache.accept(cached, package.model_dump(mode="json"), provenance, usage, now=self._now()):
                raise RetryableProviderError("Codex generation reservation expired before acceptance")
        except Exception as error:
            failure = {"type": type(error).__name__, "message": str(error)[:1000]}
            if response is not None and response.result is not None:
                # Retain the rejected draft for operator review without accepting it
                # or changing the durable invocation allowance.
                failure["rejected_result"] = response.result.model_dump(mode="json")
            self.cache.release_after_invocation_failure(cached, maximum=self.config.invocation_limit, failure=failure, now=self._now())
            if self._retry_rejected_script(error, cached, failure_code):
                raise RetryableProviderError(f"The writer's script was rejected ({str(error)[:300]}); retrying automatically with the remaining attempt") from error
            raise
        self.last_provenance, self.last_usage = provenance, usage
        return package

    def _validate(self, raw: object, request: ContentRequest) -> ContentPackage:
        package = ContentPackage.model_validate(raw)
        if package.script_routing is not None:
            raise ProviderValidationError("writer returned application-owned routing evidence")
        if normalize_content_request(package.request) != normalize_content_request(request):
            raise ProviderValidationError("host runner output source packet differs from the requested source packet")
        validate_video_package(package, request, provider_name=self.script_owner.title())
        from tubeforge.providers.content.youtube_skills import SKILL_TEMPLATES, evaluate
        if request.prompt_version in SKILL_TEMPLATES and not request.exact_script:
            evaluate(package)
        claims = tuple(claim.model_copy(update={"review_status": ClaimReviewStatus.NEEDS_REVIEW, "human_review_required": True}) if claim.time_sensitive or claim.confidence in {ConfidenceLevel.LOW, ConfidenceLevel.MEDIUM} else claim for claim in package.claims)
        return package.model_copy(update={"claims": claims})

    def _require_exact_support(self, request: ContentRequest) -> None:
        """An exact-script request needs a host runner that knows the field; an older one would reject it with a confusing error."""
        probe = generation_request_content(request.model_copy(update={"exact_script": False, "operator_script": None, "script_fit_notes": ()}))
        try:
            readiness = HostRunnerResponse.model_validate_json(self._call(str(self.config.socket_path), GenerateShortsScriptRequest(operation="PreflightContentV1", request=probe).model_dump_json().encode(), self.config.socket_timeout_seconds))
        except (RetryableProviderError, ProviderCancellation):
            raise
        except OSError as error:
            raise RetryableProviderError(f"Script runner is not reachable ({error}); retrying automatically") from error
        operations = readiness.result.provenance.get("operations", []) if readiness.ok and readiness.result else []
        if "ExactScriptV1" not in operations:
            raise ProviderValidationError(
                f"The {self.script_owner.title()} host runner does not support exact scripts yet. Install the updated runner "
                "(docs/deploy/codex-runner-runtime.md for Codex; restart scripts/run_claude_runner.sh for Claude) or run this video in assisted mode.")

    def _max_prompt_chars(self) -> int:
        """The configured ceiling, or the operator's value from the dashboard Settings page."""
        from tubeforge.core import runtime_settings
        return runtime_settings.effective_max_prompt_chars(self.script_owner, self.config.max_prompt_chars)

    def _retry_rejected_script(self, error: Exception, reservation, failure_code: str | None = None) -> bool:
        """A script that failed validation is retried by the worker while the source packet still has an attempt left.

        The two-attempt allowance is never exceeded: the next try is refused by the same cache once it is spent.
        Quota, authentication, sources and cancellation failures are not script quality problems and are not retried here.
        """
        from pydantic import ValidationError
        from tubeforge.core import runtime_settings
        if not runtime_settings.shared().value("generation.auto_retry_rejected", True):
            return False
        if not (type(error) is ProviderValidationError or isinstance(error, ValidationError)):
            return False
        if failure_code not in {None, "invalid_output", "quality_rejected"}:   # source mismatch, runner allowance, quota...: not a retry
            return False
        if "failed validation twice" in str(error):   # the writer's own repair pass already used the second attempt
            return False
        return self.cache.generation_retryable(reservation.cache_key)

    def _now(self) -> datetime:
        value = self._clock()
        return value if value.tzinfo else value.replace(tzinfo=UTC)


def _request(path: str, payload: bytes, timeout: int) -> bytes:
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(timeout)
        connection.connect(path)
        connection.sendall(payload)
        connection.shutdown(socket.SHUT_WR)
        chunks: list[bytes] = []
        total = 0
        while chunk := connection.recv(65_536):
            total += len(chunk)
            if total > 4_000_000:
                raise ProviderValidationError("host runner response exceeded the worker limit")
            chunks.append(chunk)
        if not chunks:
            raise RetryableProviderError("host runner closed without a response")
        return b"".join(chunks)
