# System Design for the AI Era — Series Plan

> **Working Title:** *System Design for the AI Era: Architecture, Scale & Distributed Reality*
> **Audience:** Software engineers leveling up from single-service coding to distributed systems, plus developers building and auditing AI-backed production systems.
> **Format:** Long-form engineering deep dives (**30–55 minutes** per episode), architecture-first with real runnable load tests, failure simulations, and side-by-side system diagrams.
> **Cadence:** **20 Episodes · 5 Modules** (no fixed calendar dates; self-contained episodes that progressively evolve one real distributed system).
> **Visual Themes & Thumbnails:**
> - Architecture & Trade-off Episodes → `"theme": "editorial-paper"` (Warm Daylight Monograph — ivory paper, charcoal ink, terracotta accents) + `thumbnail.style = "series"` (light editorial thumbnail).
> - Infrastructure & Internals Episodes → `"theme": "circuit-obsidian"` (Copper & Emerald PCB traces with travelling signal pulses) + `thumbnail.style = "series"` (obsidian PCB thumbnail).
> **Companion GitHub Repo:** **`pulsepay-sysdesign`** (*PulsePay* — a separate distributed payments, notifications & AI fraud-scoring platform; intentionally separate from `cartpulse-dsa` so DSA focuses on in-process algorithms while System Design focuses on distributed infrastructure).

---

## 1. Anti-Demonetization & Originality Standard (Enforced per Episode)

1. **Zero Cookie-Cutter Slideshows (`longform_verify.check_visual_variety`):**
   - Plain text cards (`@bullets`, `@steps`, `@compare`) stay **≤ 35%** of scenes.
   - Every episode uses **≥ 4 distinct scene kinds** (`@arch` live pulse diagrams, `@code`/`@langs`, `@bench`/`@bars`/`@table` with real measured latency/throughput numbers, `@term` runnable Docker/load-test outputs, `@chat` incident post-mortems).
2. **Runnable Companion Repo (`pulsepay-sysdesign`):**
   - Every episode adds a runnable service, Docker Compose fault-injection lab, or k6/Python load benchmark in `pulsepay-sysdesign` and links that exact commit/folder in the description.
   - Every on-screen figure, latency table, and code block is executed and verified by `proofs.py` before rendering.
3. **Distinct Channel Identity:**
   - Uses `editorial-paper` and `circuit-obsidian` (distinct from DSA's `constellations` and standalone `chalkboard-studio`/`blueprint`), with matching series thumbnails (`thumbnail.style = "series"`).
4. **Clean Graphics & Spoken Pronunciation:**
   - Graphics always use clean `AI`, `API`, `SQL`, `KV`, `CDN`, `DNS`, `SLA` (hyphenated forms like `A-I` / `K-V` are blocked by `longform_verify.py`); English Chirp 3 HD automatically spaces tech abbreviations via `speech_text.prepare_chirp_english()`.
   - Zero generic LLM filler phrases (`"in today's fast-paced world"`, `"let's dive in"`, `"game-changer"`).

---

## 2. Companion Project: `PulsePay` (`pulsepay-sysdesign`)

Why a **separate** repo from `cartpulse-dsa`?
- **`cartpulse-dsa`** teaches **in-process DSA** (memory layout, hash maps, trees, graphs, DP inside one service).
- **`pulsepay-sysdesign`** teaches **distributed systems** (multiple services, network partitions, retries, queues, caches, consensus, and AI inference pipelines).

Across the 20 episodes, `PulsePay` grows from a single monolith handling 50 RPS into a resilient multi-service payments + AI fraud-scoring platform handling 100k+ events/sec.

---

## 3. Complete 20-Episode Curriculum (5 Modules)

### Module 1 — Foundations of Scale (Episodes 1–4)
1. **Ep 01 — From 1 Server to 100k RPS: The Real Scaling Roadmap** *(Theme: `editorial-paper`)*
   - Vertical vs horizontal scaling, stateless services, load balancers (L4 vs L7), connection pooling, and why AI agents default to unscalable single-node patterns.
2. **Ep 02 — Latency Numbers, Tail Latency (P99) & Capacity Estimation** *(Theme: `circuit-obsidian`)*
   - Back-of-the-envelope math, fan-out amplification, Little's Law, and real `PulsePay` load-test histograms.
3. **Ep 03 — Caching at Scale: Redis, Write-Through vs Write-Back & Stampedes** *(Theme: `editorial-paper`)*
   - Cache-aside, thundering herd, singleflight/request coalescing, hot-key sharding, and TTL jitter.
4. **Ep 04 — Rate Limiting & Backpressure: Protecting Your System From Traffic Spikes** *(Theme: `circuit-obsidian`)*
   - Token bucket, leaky bucket, sliding window counters in Redis + Lua, and per-tenant AI token budgets.

### Module 2 — Data, Storage & Consistency (Episodes 5–9)
5. **Ep 05 — Replication, Read Replicas & Replication Lag Bugs** *(Theme: `editorial-paper`)*
   - Leader-follower, read-your-own-writes guarantees, failover, and split-brain hazards.
6. **Ep 06 — Sharding, Partitioning & Consistent Hashing** *(Theme: `circuit-obsidian`)*
   - Range vs hash partitioning, virtual nodes, resharding without downtime, and hot-partition mitigation.
7. **Ep 07 — Idempotency, Distributed Locks & Exactly-Once Payments** *(Theme: `editorial-paper`)*
   - Idempotency keys, outbox pattern, fencing tokens, and why "exactly-once delivery" is a myth (build idempotent consumers instead).
8. **Ep 08 — SQL vs NoSQL vs Time-Series vs Vector Databases** *(Theme: `circuit-obsidian`)*
   - Storage engines (B-Tree vs LSM-Tree), access patterns, hybrid search (BM25 + HNSW), and choosing the right store for `PulsePay`.
9. **Ep 09 — Distributed Transactions: 2PC, Sagas & Compensating Actions** *(Theme: `editorial-paper`)*
   - Orchestration vs choreography sagas, partial failures, and audit ledgers.

### Module 3 — Async Messaging & Event-Driven Systems (Episodes 10–13)
10. **Ep 10 — Message Queues vs Event Logs (RabbitMQ vs Kafka)** *(Theme: `circuit-obsidian`)*
    - Consumer groups, partition ordering, retention, replay, and dead-letter queues.
11. **Ep 11 — Change Data Capture (CDC), Outbox & Eventual Consistency** *(Theme: `editorial-paper`)*
    - Dual-write bug, Debezium/WAL tailing, and schema evolution.
12. **Ep 12 — Real-Time Systems: WebSockets, SSE, Long Polling & Fan-Out** *(Theme: `circuit-obsidian`)*
    - Live payment status & streaming LLM tokens (SSE vs WebSockets), backpressure, and connection gateways.
13. **Ep 13 — Search, Feeds & Ranking Pipelines at Scale** *(Theme: `editorial-paper`)*
    - Inverted indexes, fan-out on write vs read, and two-stage retrieval + reranking.

### Module 4 — AI Infrastructure & LLM Systems Design (Episodes 14–17)
14. **Ep 14 — Designing an LLM Gateway: Routing, Fallbacks, Retries & Cost Guards** *(Theme: `circuit-obsidian`)*
    - Multi-provider failover, token-bucket spend caps, streaming proxies, and semantic caching.
15. **Ep 15 — Production RAG Architecture: Chunking, Hybrid Retrieval & Freshness** *(Theme: `editorial-paper`)*
    - Ingestion pipelines, metadata filtering, ACL enforcement, and citation grounding.
16. **Ep 16 — LLM Inference Internals for System Designers: KV Cache, Batching & GPU Memory** *(Theme: `circuit-obsidian`)*
    - Prefill vs decode, continuous batching, PagedAttention, prefix caching, and latency/cost trade-offs.
17. **Ep 17 — Designing Reliable AI Agents: Sandboxes, Tool Leases, Evals & Guardrails** *(Theme: `editorial-paper`)*
    - State checkpoints, idempotent tool calls, human-in-the-loop gates, and regression eval pipelines.

### Module 5 — Resilience, Observability & Capstone (Episodes 18–20)
18. **Ep 18 — Observability: Structured Logs, Metrics, Distributed Traces & SLOs** *(Theme: `circuit-obsidian`)*
    - OpenTelemetry traces, RED/USE metrics, error budgets, and debugging cascading failures.
19. **Ep 19 — Multi-Region Architecture, CDN, DNS Failover & Disaster Recovery** *(Theme: `editorial-paper`)*
    - Active-active vs active-passive, RPO/RTO, and chaos testing.
20. **Ep 20 — Capstone: Auditing an AI-Designed Architecture (Full `PulsePay` Review)** *(Theme: `circuit-obsidian`)*
    - Taking an AI-generated architecture proposal, finding 7 production flaws, fixing them live in `pulsepay-sysdesign`, and running the final load test.
