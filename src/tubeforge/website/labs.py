"""Interactive lab configuration builder and pending component-request generator.

Evaluates whether an educational video benefits from browser-based interactive labs embedded directly
in its companion article, reuses existing GitHub labs rather than duplicating standalone labs, and
emits structured component requests whenever a required interactive component is not yet implemented
in the authoritative ``prototech-content`` registry.
"""
from __future__ import annotations

import re
from typing import Any

from tubeforge.website.contract import WebsiteContract
from tubeforge.website.models import ComponentRequest, EpisodeSourceBundle, LabConfig


_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "system-design": ("latency", "p99", "tail", "little", "cache", "shard", "load balanc", "queue", "replica", "retry"),
    "dsa": ("array", "hash", "tree", "graph", "dynamic programming", "binary search", "bit", "memory", "heap", "sort"),
    "ai": ("token", "embedding", "quantiz", "kv cache", "rag", "llm", "transformer", "inference"),
    "networking": ("dns", "tcp", "tls", "http/2", "http/3", "grpc", "rate limit", "handshake", "packet"),
    "databases": ("b-tree", "lsm", "index", "transaction", "isolation", "acid", "query plan", "wal"),
}


def detect_domain(source: EpisodeSourceBundle) -> str:
    """Infer the primary technical domain for lab suitability."""
    explicit = str(source.spec.get("website", {}).get("domain") or "").strip().lower()
    if explicit:
        return explicit
    haystack = " ".join([source.series_id, source.slug, source.title, source.summary, *source.tags]).lower()
    best_domain = "general"
    best_score = 0
    for domain, terms in _DOMAIN_KEYWORDS.items():
        score = sum(1 for term in terms if term in haystack)
        if score > best_score:
            best_score = score
            best_domain = domain
    return best_domain


def _slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "lab"


def _github_lab_fallback(source: EpisodeSourceBundle, override: str = "") -> str:
    if override.strip():
        return override.strip()
    if source.github_lab_url:
        return source.github_lab_url
    if source.github_repo_url and source.github_code_path:
        return f"{source.github_repo_url.rstrip('/')}/tree/main/{source.github_code_path.strip('/')}"
    return source.github_repo_url or ""


def _default_labs_for_episode(source: EpisodeSourceBundle, domain: str) -> list[dict[str, Any]]:
    """Build domain-grounded default lab specs when ``spec.json`` does not declare explicit ``website.labs``."""
    haystack = f"{source.slug} {source.title} {source.summary}".lower()
    github_url = _github_lab_fallback(source)
    if "latency" in haystack or "p99" in haystack or "tail" in haystack:
        return [
            {
                "lab_id": f"{source.slug}-tail-fanout",
                "title": "Tail Latency Fan-Out & Hedged Request Simulator",
                "learning_objective": "Observe how a 1% slow backend call compounds across fan-out requests and how hedged requests cut P99 latency without hiding real work.",
                "instructions": [
                    "Start with 100 downstream calls and a 1% slow-call probability to reproduce the 63% slow-page rate.",
                    "Lower the fan-out count or slow-call rate to see which change reduces user-visible P99 faster.",
                    "Enable hedged requests with a P95 trigger delay and compare tail latency against extra backend load.",
                ],
                "component_id": "tail-latency-fanout-sim",
                "placement_after_section": "One Slow Helper Slows Everyone (Tail Amplification)",
                "github_lab_url": github_url,
                "config": {
                    "fanout_calls": {"default": 100, "min": 1, "max": 200, "step": 1},
                    "slow_call_probability_pct": {"default": 1.0, "min": 0.1, "max": 10.0, "step": 0.1},
                    "fast_latency_ms": {"default": 100, "min": 10, "max": 500},
                    "slow_latency_ms": {"default": 3000, "min": 500, "max": 10000},
                    "hedged_request_enabled": {"default": False},
                    "hedge_delay_ms": {"default": 150, "min": 20, "max": 1000},
                    "sample_requests": [90, 100, 100, 110, 110, 120, 120, 130, 140, 3000],
                },
                "component_request": {
                    "domain": "system-design",
                    "required_inputs": [
                        {"name": "fanout_calls", "type": "integer", "range": [1, 200], "default": 100},
                        {"name": "slow_call_probability_pct", "type": "number", "range": [0.1, 10.0], "default": 1.0},
                        {"name": "fast_latency_ms", "type": "integer", "range": [10, 500], "default": 100},
                        {"name": "slow_latency_ms", "type": "integer", "range": [500, 10000], "default": 3000},
                        {"name": "hedged_request_enabled", "type": "boolean", "default": False},
                        {"name": "hedge_delay_ms", "type": "integer", "range": [20, 1000], "default": 150},
                    ],
                    "controls": [
                        "Fan-out call count slider",
                        "Slow-call probability (%) slider",
                        "Hedged request toggle + hedge trigger delay input",
                        "Run 1,000-page Monte Carlo trial button",
                    ],
                    "algorithm_spec": (
                        "Compute analytical slow-page probability 1 - (1 - p)^N; simulate 1,000 pages drawing N "
                        "independent call latencies (fast vs slow), reporting P50/P95/P99 and extra request load "
                        "when a hedged retry fires after hedge_delay_ms."
                    ),
                    "expected_outputs": [
                        "Analytical probability of at least one slow call (e.g. 63.4% at N=100, p=1%)",
                        "Mean vs P50 vs P99 latency comparison bar chart",
                        "Backend load overhead percentage when hedged requests are active",
                    ],
                },
            },
            {
                "lab_id": f"{source.slug}-littles-law-queue",
                "title": "Little's Law, Connection Pool Ceiling & Retry Storm Explorer",
                "learning_objective": "Calculate in-flight concurrency (L = lambda * W), find database pool saturation ceilings, and observe how unjittered retries multiply traffic during a slowdown.",
                "instructions": [
                    "Set arrival rate to 200 req/s and latency to 0.1 s, then increase latency to 2.0 s to see in-flight work jump from 20 to 400.",
                    "Test a 10-connection pool at 0.1 s query time to verify the 100 queries/s ceiling.",
                    "Turn on retries without backoff vs exponential backoff with jitter and compare effective load.",
                ],
                "component_id": "littles-law-queue-sim",
                "placement_after_section": "Little's Law, Connection Pools, and Retry Storms",
                "github_lab_url": github_url,
                "config": {
                    "arrival_rate_rps": {"default": 200, "min": 10, "max": 2000, "step": 10},
                    "service_time_seconds": {"default": 0.1, "min": 0.01, "max": 5.0, "step": 0.05},
                    "db_pool_connections": {"default": 10, "min": 1, "max": 200, "step": 1},
                    "retry_multiplier": {"default": 3, "min": 1, "max": 6, "step": 1},
                    "backoff_strategy": {"default": "none", "options": ["none", "fixed", "exponential_jitter"]},
                },
                "component_request": {
                    "domain": "system-design",
                    "required_inputs": [
                        {"name": "arrival_rate_rps", "type": "number", "range": [10, 2000], "default": 200},
                        {"name": "service_time_seconds", "type": "number", "range": [0.01, 5.0], "default": 0.1},
                        {"name": "db_pool_connections", "type": "integer", "range": [1, 200], "default": 10},
                        {"name": "retry_multiplier", "type": "integer", "range": [1, 6], "default": 3},
                        {"name": "backoff_strategy", "type": "enum", "values": ["none", "fixed", "exponential_jitter"]},
                    ],
                    "controls": [
                        "Arrival rate (req/s) slider",
                        "Service time (seconds) slider",
                        "Database connection pool size input",
                        "Retry strategy selector (none / fixed / exponential with jitter)",
                    ],
                    "algorithm_spec": (
                        "Compute L = arrival_rate_rps * service_time_seconds and pool ceiling C = db_pool_connections / "
                        "service_time_seconds; mark system saturated when arrival_rate_rps > C and plot queue depth "
                        "growth over 60 seconds with and without retry amplification and jitter."
                    ),
                    "expected_outputs": [
                        "In-flight requests (L) and DB pool throughput ceiling (queries/s)",
                        "Saturation warning badge and queue backlog curve over time",
                        "Effective amplified RPS under retry storm vs bounded jittered retries",
                    ],
                },
            },
        ]

    if domain == "dsa":
        return [
            {
                "lab_id": f"{source.slug}-visualizer",
                "title": f"{source.title} — Step-by-Step Visualizer",
                "learning_objective": "Step through the episode's data structure layout and operations with editable inputs.",
                "instructions": [
                    "Edit the sample input array or keys and step forward one operation at a time.",
                    "Compare memory access count and operation complexity against the naive baseline.",
                ],
                "component_id": "dsa-step-visualizer",
                "placement_after_section": "How It Works Under the Hood",
                "github_lab_url": github_url,
                "config": {"mode": "step_array", "initial_input": [4, 7, 1, 9, 2], "show_memory_offsets": True},
            }
        ]

    if domain == "ai":
        return [
            {
                "lab_id": f"{source.slug}-ai-calculator",
                "title": f"{source.title} — Model Memory & Token Estimator",
                "learning_objective": "Explore how context length, batch size and quantization change memory and latency.",
                "instructions": [
                    "Adjust parameter count, precision bits and context window size.",
                    "Inspect weight memory vs KV-cache footprint.",
                ],
                "component_id": "ai-memory-calculator",
                "placement_after_section": "Capacity and Memory Trade-Offs",
                "github_lab_url": github_url,
                "config": {"params_billions": 8, "precision_bits": 16, "context_tokens": 8192, "batch_size": 4},
            }
        ]

    if domain in {"system-design", "networking", "databases"}:
        return [
            {
                "lab_id": f"{source.slug}-interactive-sim",
                "title": f"{source.title} — Interactive Request Flow Simulator",
                "learning_objective": "Adjust workload parameters and observe latency, throughput and bottleneck shifts.",
                "instructions": [
                    "Modify arrival traffic and failure rate to inspect how the architecture responds.",
                    "Compare baseline configuration against the hardened design from the episode.",
                ],
                "component_id": f"{domain}-flow-sim",
                "placement_after_section": "Architecture & Trade-Offs",
                "github_lab_url": github_url,
                "config": {"rps": 100, "failure_rate_pct": 1.0, "timeout_ms": 500},
            }
        ]

    return []


def build_labs(
    source: EpisodeSourceBundle,
    contract: WebsiteContract,
) -> tuple[list[LabConfig], list[ComponentRequest]]:
    """Build validated interactive lab configs and pending component requests for unsupported components."""
    website_cfg = source.spec.get("website", {})
    if website_cfg.get("interactive_labs") is False:
        return [], []

    domain = detect_domain(source)
    raw_labs = website_cfg.get("labs")
    if not isinstance(raw_labs, list):
        raw_labs = _default_labs_for_episode(source, domain)

    labs: list[LabConfig] = []
    requests: list[ComponentRequest] = []
    seen_ids: set[str] = set()
    seen_req_components: set[str] = set()

    for idx, item in enumerate(raw_labs, start=1):
        if not isinstance(item, dict):
            continue
        lab_id = _slugify(str(item.get("lab_id") or f"{source.slug}-lab-{idx}"))
        if lab_id in seen_ids:
            continue
        seen_ids.add(lab_id)
        component_id = _slugify(str(item.get("component_id") or f"{domain}-sim"))
        github_lab_url = _github_lab_fallback(source, str(item.get("github_lab_url") or ""))
        supported = contract.is_component_supported(component_id)
        instructions = [str(x).strip() for x in item.get("instructions", []) if str(x).strip()]
        if not instructions:
            instructions = ["Run the scenario with the default values, then vary one input at a time."]
        cfg = item.get("config") if isinstance(item.get("config"), dict) else {}

        lab = LabConfig(
            lab_id=lab_id,
            title=str(item.get("title") or f"{source.title} Lab {idx}").strip(),
            learning_objective=str(item.get("learning_objective") or source.summary or source.title).strip(),
            instructions=instructions,
            component_id=component_id,
            config=cfg,
            github_lab_url=github_lab_url,
            article_slug=source.slug,
            episode_id=source.episode_id,
            placement_after_section=str(item.get("placement_after_section") or "Interactive Walkthrough").strip(),
            supported_by_website=supported,
            contract_status=contract.status,
        )
        labs.append(lab)

        if not supported and component_id not in seen_req_components:
            seen_req_components.add(component_id)
            req_meta = item.get("component_request") if isinstance(item.get("component_request"), dict) else {}
            req_inputs = req_meta.get("required_inputs")
            if not isinstance(req_inputs, list) or not req_inputs:
                req_inputs = [{"name": k, "sample_config": v} for k, v in cfg.items()]
            controls = [str(c) for c in req_meta.get("controls", []) if str(c).strip()] or [
                f"Interactive controls for {', '.join(cfg.keys()) or 'simulation parameters'}",
                "Reset to episode defaults button",
            ]
            expected = [str(o) for o in req_meta.get("expected_outputs", []) if str(o).strip()] or [
                "Live numerical readout updating on every control change",
                "Visual comparison chart matching the episode's verified figures",
            ]
            requests.append(
                ComponentRequest(
                    request_id=f"req-{component_id}",
                    component_id=component_id,
                    title=str(req_meta.get("title") or lab.title),
                    domain=str(req_meta.get("domain") or domain),
                    educational_objective=lab.learning_objective,
                    required_inputs=req_inputs,
                    controls=controls,
                    algorithm_spec=str(
                        req_meta.get("algorithm_spec")
                        or f"Deterministic browser-side simulation for {lab.title}; mirrors the reference GitHub lab."
                    ),
                    expected_outputs=expected,
                    fallback_github_url=github_lab_url,
                    requested_by_episode=source.episode_id,
                    article_slug=source.slug,
                )
            )

    return labs, requests
