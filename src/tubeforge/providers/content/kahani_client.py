"""Worker-side Kahani host client with durable single-writer and attempt fencing."""
from __future__ import annotations

from tubeforge.core.errors import ProviderValidationError, RetryableProviderError
from tubeforge.db.repositories import CachedGeneration, GenerationExhausted
from tubeforge.domain.contracts import ContentRequest, generation_request_content
from tubeforge.providers.content.host_runner_protocol import GenerateKahaniPlanRequest, HostRunnerResponse, encode_request
from tubeforge.providers.content.kahani_binding import bind_kahani_output
from tubeforge.providers.content.kahani_runner import prepare_kahani


class KahaniHostClient:
    """Use an existing owner-specific host provider's transport and durable cache."""

    def __init__(self, provider):
        self.provider = provider

    def cached(self, request: ContentRequest, *, verified_sources_required: bool = True,
               next_part_queued: bool = False):
        """Read and revalidate an accepted writer record without contacting a runner."""
        provider = self.provider
        provider._require_owner(request)
        host_request = generation_request_content(request)
        probe = GenerateKahaniPlanRequest(operation='PreflightKahaniPlanV1', request=host_request,
                                           verified_sources_required=verified_sources_required,
                                           next_part_queued=next_part_queued)
        prepared = prepare_kahani(probe, max_chars=provider._max_prompt_chars())
        cached = provider.cache.accepted(request, provider.provider_name, provider.config.model, request.prompt_version)
        if cached is None:
            return None
        expected = {'resource_hashes': prepared.resource_hashes, 'prompt_sha256': prepared.prompt_sha256,
                    'schema_sha256': prepared.schema_sha256}
        if any(cached.provenance.get(key) != value for key, value in expected.items()):
            raise ProviderValidationError('Kahani prompt, schema or skill resources differ; review the request or redeploy the host wheel')
        try:
            plan = bind_kahani_output(cached.package, request, verified_sources_required=verified_sources_required,
                                      next_part_queued=next_part_queued)
        except ValueError as error:
            raise ProviderValidationError('Cached Kahani output failed validation; operator review is required.') from error
        provider.last_provenance, provider.last_usage = cached.provenance, cached.usage
        return plan

    def generate(self, request: ContentRequest, *, verified_sources_required: bool = True,
                 next_part_queued: bool = False):
        provider = self.provider
        provider._require_owner(request)
        provider.last_provenance = provider.last_usage = None
        host_request = generation_request_content(request)
        common = {'request': host_request, 'verified_sources_required': verified_sources_required,
                  'next_part_queued': next_part_queued}
        generation = GenerateKahaniPlanRequest(**common)
        preflight = GenerateKahaniPlanRequest(operation='PreflightKahaniPlanV1', **common)
        prepared = prepare_kahani(preflight, max_chars=provider._max_prompt_chars())
        expected = {'resource_hashes': prepared.resource_hashes, 'prompt_sha256': prepared.prompt_sha256,
                    'schema_sha256': prepared.schema_sha256}

        def validate(raw):
            try:
                return bind_kahani_output(raw, request, verified_sources_required=verified_sources_required,
                                          next_part_queued=next_part_queued)
            except ValueError as error:
                # Never echo the generated script or supplied source material in errors.
                raise ProviderValidationError('Kahani output failed validation; inspect the saved draft.') from error

        def check_identity(provenance):
            if any(provenance.get(key) != value for key, value in expected.items()):
                raise ProviderValidationError('Kahani prompt, schema or skill resources differ; review the request or redeploy the host wheel')

        cached = provider.cache.accepted(request, provider.provider_name, provider.config.model, request.prompt_version)
        if cached is not None:
            check_identity(cached.provenance)
            plan = validate(cached.package)
            provider.last_provenance, provider.last_usage = cached.provenance, cached.usage
            return plan

        def call(message):
            response = HostRunnerResponse.model_validate_json(provider._call(
                str(provider.config.socket_path), encode_request(message), provider.config.socket_timeout_seconds))
            if not response.ok or response.failure or response.result is None:
                provider._runner_failure(response)
            return response

        ready = call(preflight).result
        check_identity(ready.provenance)
        if not ready.provenance.get('preflight') or not ready.provenance.get('generation_available') or 'GenerateKahaniPlanV1' not in ready.provenance.get('operations', []):
            raise ProviderValidationError('Host runner does not support Kahani generation; redeploy the host wheel')
        reservation = provider.cache.reserve_or_get(request, provider.provider_name, provider.config.model,
                                                    request.prompt_version, now=provider._now(),
                                                    reservation_seconds=provider.config.reservation_seconds)
        if isinstance(reservation, CachedGeneration):
            check_identity(reservation.provenance)
            plan = validate(reservation.package)
            provider.last_provenance, provider.last_usage = reservation.provenance, reservation.usage
            return plan
        if isinstance(reservation, GenerationExhausted):
            raise ProviderValidationError('The two-attempt limit for this source packet is exhausted; operator review is required')
        if reservation is None:
            raise RetryableProviderError('Kahani generation is already reserved; retry after its lease expires')
        if not provider.cache.consume_invocation(reservation, maximum=provider.config.invocation_limit, now=provider._now()):
            provider.cache.release_after_invocation_failure(reservation, maximum=0,
                failure={'message': 'shared source-packet allowance exhausted'}, now=provider._now())
            raise ProviderValidationError('The two-attempt limit for this source packet is exhausted; operator review is required')
        response = None
        try:
            # Keep the response for the authenticated rejection record, including rejected drafts.
            response = HostRunnerResponse.model_validate_json(provider._call(
                str(provider.config.socket_path), encode_request(generation), provider.config.socket_timeout_seconds))
            if not response.ok or response.failure or response.result is None:
                provider._runner_failure(response)
            check_identity(response.result.provenance)
            plan = validate(response.result.package)
            provenance = {**response.result.provenance, 'cache_key': reservation.cache_key,
                          'provider': provider.provider_name, 'prompt_version': request.prompt_version}
            usage = dict(response.result.usage)
            if not provider.cache.accept(reservation, plan.model_dump(mode='json'), provenance, usage, now=provider._now()):
                raise RetryableProviderError('Kahani generation reservation expired before acceptance')
        except Exception as error:
            failure = {'type': type(error).__name__, 'message': str(error)[:1000]}
            if response is not None and response.result is not None:
                failure['rejected_result'] = response.result.model_dump(mode='json')
            provider.cache.release_after_invocation_failure(reservation, maximum=provider.config.invocation_limit,
                                                            failure=failure, now=provider._now())
            raise
        provider.last_provenance, provider.last_usage = provenance, usage
        return plan
