"""Interactive lab manifest builder and pending component-request generator.

Conforms strictly to ``prototech-content/schemas/lab.schema.json``:
- Supported components emit ``{schema, id, title, description, component, config, [source]}``.
- Unsupported components emit ``{schema, id, title, description, externalUrl, [source]}`` PLUS a
  structured local ``ComponentRequest`` (kept outside ``prototech-content/labs/``) so the article
  remains schema-valid and publishable without waiting for new website code.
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


def _github_fallback_url(source: EpisodeSourceBundle, override: str = "") -> str:
    if override.strip():
        return override.strip()
    if source.github_lab_url:
        return source.github_lab_url
    if source.github_repo_url and source.github_code_path:
        return f"{source.github_repo_url.rstrip('/')}/tree/main/{source.github_code_path.strip('/')}"
    return source.github_repo_url or ""


def _default_labs_for_episode(source: EpisodeSourceBundle, domain: str) -> list[dict[str, Any]]:
    haystack = f"{source.slug} {source.title} {source.summary}".lower()
    github_url = _github_fallback_url(source)
    if "latency" in haystack or "p99" in haystack or "tail" in haystack:
        return [
            {
                "lab_id": f"{source.slug}-tail-fanout",
                "title": "Tail Latency Fan-Out & Hedged Request Simulator",
                "description": (
                    "Observe how a 1% slow backend call compounds across fan-out requests and how "
                    "hedged reads cut P99 latency at the cost of bounded extra load."
                ),
                "instructions": [
                    "Start with 100 downstream calls and a 1% slow-call probability to reproduce the 63.4% slow-page rate.",
                    "Lower the fan-out count or slow-call rate to compare which lever reduces user-visible P99 faster.",
                    "Enable hedged reads after a P95 trigger delay and compare tail latency against extra backend load.",
                ],
                "component_id": "tail-latency-fanout-sim",
                "placement_after_section": "One Slow Helper Slows Everyone",
                "external_url": github_url,
                "config": {
                    "fanoutCalls": 100,
                    "slowCallProbabilityPct": 1.0,
                    "fastLatencyMs": 100,
                    "slowLatencyMs": 3000,
                    "hedgedReadEnabled": False,
                    "hedgeDelayMs": 150,
                },
                "component_request": {
                    "domain": "system-design",
                    "required_inputs": [
                        {"name": "fanoutCalls", "type": "integer", "range": [1, 200], "default": 100},
                        {"name": "slowCallProbabilityPct", "type": "number", "range": [0.1, 10.0], "default": 1.0},
                        {"name": "fastLatencyMs", "type": "integer", "range": [10, 500], "default": 100},
                        {"name": "slowLatencyMs", "type": "integer", "range": [500, 10000], "default": 3000},
                        {"name": "hedgedReadEnabled", "type": "boolean", "default": False},
                        {"name": "hedgeDelayMs", "type": "integer", "range": [20, 1000], "default": 150},
                    ],
                    "controls": [
                        "Fan-out call count slider",
                        "Slow-call probability (%) slider",
                        "Hedged read toggle + hedge delay input",
                        "Run 1,000-page trial button",
                    ],
                    "algorithm_spec": (
                        "Compute analytical slow-page probability 1 - (1 - p)^N; simulate 1,000 pages drawing N "
                        "independent call latencies, reporting mean, P50, P95, P99 and extra read overhead when "
                        "hedged reads fire after hedgeDelayMs."
                    ),
                    "expected_outputs": [
                        "Analytical slow-page probability (e.g. 63.4% at N=100, p=1%)",
                        "Mean vs P50 vs P99 latency comparison chart",
                        "Extra backend load percentage when hedged reads are enabled",
                    ],
                },
            },
            {
                "lab_id": f"{source.slug}-littles-law-queue",
                "title": "Little's Law, Connection Pool Ceiling & Retry Storm Explorer",
                "description": (
                    "Compare steady-state concurrency (L = lambda * W), database pool throughput ceilings, "
                    "and constant-rate overload backlog growth with and without jittered retries."
                ),
                "instructions": [
                    "Set arrival rate to 200 req/s and service time to 0.05 s (10 in flight), then raise service time to 2.0 s to see why 400 steady-state workers would be needed.",
                    "Cap workers at 100 (50 completions/s) to observe constant-rate overload backlog growth of 150 req/s (9,000 queued requests per minute).",
                    "Test a 10-connection pool at 0.1 s vs 1.0 s query time and compare unjittered vs jittered retries.",
                ],
                "component_id": "littles-law-queue-sim",
                "placement_after_section": "Little's Law, Connection Pools, and Retry Storms",
                "external_url": github_url,
                "config": {
                    "arrivalRateRps": 200,
                    "serviceTimeSeconds": 0.05,
                    "workerCount": 100,
                    "dbPoolConnections": 10,
                    "retryAttempts": 3,
                    "backoffStrategy": "none",
                },
                "component_request": {
                    "domain": "system-design",
                    "required_inputs": [
                        {"name": "arrivalRateRps", "type": "number", "range": [10, 2000], "default": 200},
                        {"name": "serviceTimeSeconds", "type": "number", "range": [0.01, 5.0], "default": 0.05},
                        {"name": "workerCount", "type": "integer", "range": [1, 1000], "default": 100},
                        {"name": "dbPoolConnections", "type": "integer", "range": [1, 200], "default": 10},
                        {"name": "retryAttempts", "type": "integer", "range": [1, 6], "default": 3},
                        {"name": "backoffStrategy", "type": "enum", "values": ["none", "fixed", "exponential_jitter"]},
                    ],
                    "controls": [
                        "Arrival rate (req/s) slider",
                        "Service time (seconds) slider",
                        "Worker count and DB pool size inputs",
                        "Retry strategy selector (none / fixed / exponential with jitter)",
                    ],
                    "algorithm_spec": (
                        "Compute steady-state concurrency required L = arrivalRateRps * serviceTimeSeconds, "
                        "maximum worker completion rate workerCount / serviceTimeSeconds, DB pool ceiling "
                        "dbPoolConnections / serviceTimeSeconds, and constant-rate overload backlog growth over 60 seconds."
                    ),
                    "expected_outputs": [
                        "Steady-state in-flight concurrency vs actual worker/pool capacity",
                        "Overload backlog growth in queued requests per minute",
                        "Effective traffic multiplier under unjittered vs jittered retries",
                    ],
                },
            },
        ]

    if domain == "dsa":
        return [
            {
                "lab_id": f"{source.slug}-visualizer",
                "title": f"{source.title} — Step-by-Step Visualizer",
                "description": "Step through the episode's data structure layout and operations with editable inputs.",
                "instructions": [
                    "Edit the sample input array and step forward one operation at a time.",
                    "Compare memory access count against the naive baseline.",
                ],
                "component_id": "sorting-visualizer",
                "placement_after_section": "How It Works Under the Hood",
                "external_url": github_url,
                "config": {"algorithm": "bubble", "values": [4, 7, 1, 9, 2]},
            }
        ]

    if domain == "ai":
        return [
            {
                "lab_id": f"{source.slug}-ai-calculator",
                "title": f"{source.title} — Model Memory & Token Estimator",
                "description": "Explore how context length, batch size, and quantization change memory and latency.",
                "instructions": ["Adjust parameter count, precision bits, and context window size."],
                "component_id": "ai-memory-calculator",
                "placement_after_section": "Capacity and Memory Trade-Offs",
                "external_url": github_url,
                "config": {"paramsBillions": 8, "precisionBits": 16, "contextTokens": 8192, "batchSize": 4},
            }
        ]

    if domain in {"system-design", "networking", "databases"}:
        return [
            {
                "lab_id": f"{source.slug}-interactive-sim",
                "title": f"{source.title} — Interactive Request Flow Simulator",
                "description": "Adjust workload parameters and observe latency, throughput, and bottleneck shifts.",
                "instructions": ["Modify arrival traffic and failure rate to inspect how the architecture responds."],
                "component_id": f"{domain}-flow-sim",
                "placement_after_section": "Architecture & Trade-Offs",
                "external_url": github_url,
                "config": {"rps": 100, "failureRatePct": 1.0, "timeoutMs": 500},
            }
        ]

    return []


def build_labs(
    source: EpisodeSourceBundle,
    contract: WebsiteContract,
) -> tuple[list[LabConfig], list[ComponentRequest]]:
    """Build schema-valid website lab manifests and local pending component requests."""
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
        lab_id = _slugify(str(item.get("lab_id") or item.get("id") or f"{source.slug}-lab-{idx}"))
        if lab_id in seen_ids:
            continue
        seen_ids.add(lab_id)
        component_id = _slugify(str(item.get("component_id") or item.get("component") or f"{domain}-sim"))
        external_url = _github_fallback_url(
            source, str(item.get("external_url") or item.get("externalUrl") or item.get("github_lab_url") or "")
        )
        source_url = str(item.get("source") or "").strip() or (source.github_repo_url or "")
        supported = contract.is_component_supported(component_id)
        external_verified = bool(item.get("external_lab_verified")) and bool(external_url)
        instructions = [str(x).strip() for x in item.get("instructions", []) if str(x).strip()]
        cfg = item.get("config") if isinstance(item.get("config"), dict) else {}
        desc = str(item.get("description") or item.get("learning_objective") or source.summary or source.title).strip()
        title = str(item.get("title") or f"{source.title} Lab {idx}").strip()

        # Emit a website lab manifest (which renders as an interactive panel or "Open lab" link in
        # prototech-web) ONLY when the component is natively supported OR an external runnable lab
        # URL is explicitly verified. Otherwise emit ONLY the local pending ComponentRequest so a
        # README-only forthcoming folder is never presented as a runnable lab.
        if supported or external_verified:
            labs.append(
                LabConfig(
                    lab_id=lab_id,
                    title=title,
                    description=desc,
                    component_id=component_id,
                    config=cfg,
                    external_url=external_url,
                    source_url=source_url,
                    article_slug=source.slug,
                    episode_id=source.episode_id,
                    placement_after_section=str(item.get("placement_after_section") or "Interactive Walkthrough").strip(),
                    supported_by_website=supported,
                    instructions=instructions,
                )
            )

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
                    title=str(req_meta.get("title") or title),
                    domain=str(req_meta.get("domain") or domain),
                    educational_objective=desc,
                    required_inputs=req_inputs,
                    controls=controls,
                    algorithm_spec=str(
                        req_meta.get("algorithm_spec")
                        or f"Deterministic browser-side simulation for {title}."
                    ),
                    expected_outputs=expected,
                    fallback_github_url=external_url,
                    requested_by_episode=source.episode_id,
                    article_slug=source.slug,
                )
            )

    return labs, requests
