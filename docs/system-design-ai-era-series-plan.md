# System Design for the AI Era — Complete 30-Episode Series Plan

> **New episode editorial target:** Plan 5–7 core concepts in 20–30 minutes. For each concept, move from (1) a relatable question, (2) a plain mental model, and (3) an everyday analogy or small example to (4) the name and visual mechanics, (5) a failure or trade-off, and optionally (6) compact code or a real number. The first three steps are required. This target supersedes older duration and coverage targets below for new episodes; existing episodes stay unchanged. The opt-in `teaching_quality` gate is being implemented and does not establish creative quality by itself.

> **Working Title:** *System Design for the AI Era: Complete 30-Episode Architecture, Scale & Distributed Reality Course*
> **Audience:** Software engineers leveling up from single-service coding to distributed systems, plus developers building and auditing AI-backed production systems.
> **Format:** Long-form engineering deep dives (**35–60 minutes** per episode), architecture-first with real runnable load tests, failure simulations, and side-by-side system diagrams.
> **Cadence:** **30 Episodes · 7 Modules** (no fixed calendar dates; self-contained episodes that progressively evolve one real distributed system).
> **Visual Themes & Thumbnails:**
> - Architecture, Trade-offs & Case Studies → `"theme": "editorial-paper"` (Warm Daylight Monograph — ivory paper, charcoal ink, terracotta accents) + `thumbnail.style = "series"` (light editorial thumbnail).
> - Infrastructure, Protocols & Internals → `"theme": "circuit-obsidian"` (Copper & Emerald PCB traces with travelling signal pulses) + `thumbnail.style = "series"` (obsidian PCB thumbnail).
> **Companion GitHub Repo:** **`pulsepay-sysdesign`** (*PulsePay* — a separate \$0 local distributed payments, notifications & AI fraud-scoring platform; intentionally separate from `cartpulse-dsa` so DSA focuses on in-process algorithms while System Design focuses on distributed infrastructure).

---

## 1. Anti-Demonetization & Originality Standard (Enforced per Episode)

1. **Zero Cookie-Cutter Slideshows & Full First-Principles Depth (`longform_verify.check_visual_variety`):**
   - New episodes target **20–30 minutes** with 5–7 core concepts (never a 4-minute overview) and explains every single concept from first principles (never assuming the viewer already knows what an L4/L7 load balancer, sticky session, health check, or PgBouncer is).
   - Text cards (`@pointer`, `@bullets`, `@steps`, `@compare`, `@table`) stay **≤ 20%** of scenes (`"teaching_quality": true`); mix animated visualizers (`@route`, `@curve`, `@array`, `@arch`), custom generated conceptual illustrations (`@image`), `@code`/`@langs`, `@bench`/`@bars`/`@table`, `@term`, and `@chat`.
   - Background music defaults to **`-28 dB` below voice** (`DEFAULT_BED_BELOW_VOICE_DB = 28.0`) so narration stays effortless over 40–60 minutes.
2. **Runnable \$0 Local Companion Repo (`pulsepay-sysdesign`):**
   - Every episode adds a small, isolated local lab (`ep01/`, `ep04-cache/`, etc.) running 1–2 lightweight open-source containers (FastAPI, Nginx, Redis/Valkey, PostgreSQL, Redpanda/RabbitMQ, local mock LLM server) and links that exact folder in the description.
   - Every on-screen figure, latency table, and code block is executed and verified by `proofs.py` before rendering.
3. **Distinct Channel Identity:**
   - Alternates `editorial-paper` and `circuit-obsidian` (distinct from DSA's `constellations` and standalone `chalkboard-studio`/`blueprint`), with matching series thumbnails (`thumbnail.style = "series"`).
4. **Clean Graphics & Spoken Pronunciation:**
   - Graphics always use clean `AI`, `API`, `SQL`, `KV`, `CDN`, `DNS`, `SLA` (hyphenated forms like `A-I` / `K-V` are blocked by `longform_verify.py`); English Chirp 3 HD automatically spaces tech abbreviations via `speech_text.prepare_chirp_english()`.
   - Zero generic LLM filler phrases (`"in today's fast-paced world"`, `"let's dive in"`, `"game-changer"`).

---

## 2. Companion Project: `PulsePay` (`pulsepay-sysdesign`)

Why a **separate** repo from `cartpulse-dsa`?
- **`cartpulse-dsa`** teaches **in-process DSA** (memory layout, hash maps, trees, graphs, DP inside one service).
- **`pulsepay-sysdesign`** teaches **distributed systems** (multiple services, network partitions, retries, queues, caches, consensus, and AI inference pipelines).

Across the 30 episodes, `PulsePay` grows from a single monolith handling 50 RPS into a resilient multi-region payments + real-time notifications + AI fraud-scoring platform handling 100k+ events/sec — with every lab runnable locally for \$0.

---

## 3. Complete 30-Episode Curriculum (7 Modules)

### Summary by Module

| Module | Episodes | Focus | Target Length |
| --- | --- | --- | --- |
| **1. Networking, Scaling & Traffic Control** | Ep 01–05 | Scaling roadmap, DNS/TCP/HTTP/gRPC, Latency/P99 & capacity math, Caching, Rate limiting & backpressure | 35–55 min |
| **2. Data, Storage & Distributed Consistency** | Ep 06–11 | Replication, Sharding & consistent hashing, Storage engines (SQL/NoSQL/Vector), Idempotency & locks, Consensus/Raft/CRDTs, Sagas & 2PC | 40–60 min |
| **3. Async Messaging, Streaming & Pipelines** | Ep 12–16 | Queues vs Kafka, CDC & Outbox, Distributed job schedulers & durable workflows, Real-time WebSockets/SSE, Batch vs Stream analytics | 40–55 min |
| **4. Media, Security & Production Operations** | Ep 17–21 | Object storage/CDN/media pipelines, Auth/OAuth/Multi-tenancy, Zero-downtime deploys & DB migrations, Observability & SLOs, Multi-region DR & chaos | 40–55 min |
| **5. AI Infrastructure & LLM Systems Design** | Ep 22–26 | LLM Gateway & cost guards, Production RAG architecture, LLM inference & KV-cache/GPU memory, Reliable AI agents & sandboxes, AI Evals/Routing/FinOps | 45–60 min |
| **6. Classic Real-World Case Studies** | Ep 27–29 | Distributed IDs & URL Shortener, Real-Time Chat & Presence, Geospatial & Ride-Hailing | 45–60 min |
| **7. Capstone** | Ep 30 | Auditing & fixing an AI-designed full `PulsePay` architecture under live load | 50–60 min |

---

### Module 1 — Networking, Scaling & Traffic Control (Ep 01–05)

- **Ep 01 — From 1 Server to 100k RPS: The Real Scaling Roadmap** *(Theme: `editorial-paper`)*
  - Vertical vs horizontal scaling, stateless services, L4 vs L7 load balancers, connection pooling, and why AI agents default to unscalable single-node patterns.
- **Ep 02 — Networking for System Designers: DNS, TCP/TLS, HTTP/2, HTTP/3 & gRPC** *(Theme: `circuit-obsidian`)*
  - Handshake costs, keep-alives, head-of-line blocking, gRPC vs REST vs GraphQL, and reverse proxy / API gateway trade-offs.
- **Ep 03 — Latency Numbers, Tail Latency (P99) & Capacity/Cost Estimation** *(Theme: `editorial-paper`)*
  - Back-of-the-envelope math, fan-out amplification, Little's Law, cloud egress traps, and real `PulsePay` latency histograms.
- **Ep 04 — Caching at Scale: Redis, Eviction, Stampedes & Request Coalescing** *(Theme: `circuit-obsidian`)*
  - Cache-aside vs write-through vs write-back, thundering herd, singleflight, hot-key sharding, and TTL jitter.
- **Ep 05 — Rate Limiting, Circuit Breakers & Backpressure** *(Theme: `editorial-paper`)*
  - Token bucket, sliding window in Redis + Lua, bulkheads, load shedding, and per-tenant AI token budgets.

### Module 2 — Data, Storage & Distributed Consistency (Ep 06–11)

- **Ep 06 — Replication, Read Replicas & Replication Lag Bugs** *(Theme: `circuit-obsidian`)*
  - Leader-follower, read-your-own-writes guarantees, failover, and split-brain hazards.
- **Ep 07 — Sharding, Partitioning & Consistent Hashing** *(Theme: `editorial-paper`)*
  - Range vs hash partitioning, virtual nodes, resharding without downtime, and hot-partition mitigation.
- **Ep 08 — Storage Engines Deep Dive: B-Trees, LSM-Trees, Columnar & Vector Indexes** *(Theme: `circuit-obsidian`)*
  - SQL vs NoSQL vs Time-Series vs Vector DBs (`pgvector` / HNSW), write amplification, and picking the right store for `PulsePay`.
- **Ep 09 — Idempotency, Distributed Locks & Fencing Tokens** *(Theme: `editorial-paper`)*
  - Idempotency keys, why Redis locks fail without fencing tokens, and building exactly-once payment effects.
- **Ep 10 — Consensus, Leader Election, Vector Clocks & CRDTs** *(Theme: `circuit-obsidian`)*
  - Raft intuition, etcd/ZooKeeper leases, CAP/PACELC in real life, and conflict-free collaborative state.
- **Ep 11 — Distributed Transactions: 2PC, Sagas & Audit Ledgers** *(Theme: `editorial-paper`)*
  - Orchestration vs choreography sagas, compensating actions, and double-entry ledgers in `PulsePay`.

### Module 3 — Async Messaging, Streaming & Pipelines (Ep 12–16)

- **Ep 12 — Message Queues vs Event Logs (RabbitMQ vs Kafka/Redpanda)** *(Theme: `circuit-obsidian`)*
  - Consumer groups, partition ordering, retention, replay, and dead-letter queues.
- **Ep 13 — Dual-Write Bugs, Transactional Outbox & Change Data Capture (CDC)** *(Theme: `editorial-paper`)*
  - Solving DB + queue inconsistency, WAL tailing, and backwards-compatible schema evolution.
- **Ep 14 — Distributed Job Schedulers, Worker Leases & Durable Workflows** *(Theme: `circuit-obsidian`)*
  - Cron at scale, heartbeats, ownership fencing, exponential backoff with jitter, and Temporal-style durable execution.
- **Ep 15 — Real-Time Systems: WebSockets, SSE, Long Polling & Fan-Out** *(Theme: `editorial-paper`)*
  - Live payment status & streaming LLM tokens (SSE vs WebSockets), sticky connections, and backpressure.
- **Ep 16 — Batch vs Stream Processing, Windowed Aggregations & Data Lakes** *(Theme: `circuit-obsidian`)*
  - OLTP vs OLAP separation, tumbling/sliding windows, Parquet/Iceberg mental model, and real-time fraud feature pipelines.

### Module 4 — Media, Security & Production Operations (Ep 17–21)

- **Ep 17 — Object Storage, CDNs, Presigned Uploads & Async Media Pipelines** *(Theme: `editorial-paper`)*
  - S3-style blob storage, multipart uploads, edge caching/invalidation, and video/image worker queues.
- **Ep 18 — Auth, Security & Multi-Tenancy at Scale** *(Theme: `circuit-obsidian`)*
  - OAuth2/OIDC, JWT vs opaque sessions, RBAC/ABAC, secrets rotation, WAF/DDoS, and noisy-neighbor tenant isolation.
- **Ep 19 — Zero-Downtime Deployments, Feature Flags & Expand-Contract DB Migrations** *(Theme: `editorial-paper`)*
  - Blue/green, canary rollouts, safe schema changes on billion-row tables, and instant rollbacks.
- **Ep 20 — Observability: Structured Logs, Metrics, Distributed Traces & SLOs** *(Theme: `circuit-obsidian`)*
  - OpenTelemetry traces, RED/USE metrics, error budgets, and pinpointing cascading failures.
- **Ep 21 — Multi-Region Architecture, DNS Failover & Chaos Engineering** *(Theme: `editorial-paper`)*
  - Active-active vs active-passive, RPO/RTO trade-offs, and automated fault injection in `PulsePay`.

### Module 5 — AI Infrastructure & LLM Systems Design (Ep 22–26)

- **Ep 22 — Designing an LLM Gateway: Routing, Fallbacks, Retries & Spend Caps** *(Theme: `circuit-obsidian`)*
  - Multi-provider failover, durable budget ledgers, streaming proxies, and semantic caching (tested with a \$0 local mock LLM server).
- **Ep 23 — Production RAG Architecture: Chunking, Hybrid Retrieval & Freshness** *(Theme: `editorial-paper`)*
  - Ingestion pipelines, BM25 + vector hybrid search, metadata & ACL filtering, reranking, and citation grounding.
- **Ep 24 — LLM Inference Internals: Prefill vs Decode, KV Cache & Continuous Batching** *(Theme: `circuit-obsidian`)*
  - GPU HBM bottlenecks, PagedAttention, prefix caching, quantization, and latency/cost sizing.
- **Ep 25 — Designing Reliable AI Agents: Sandboxes, Tool Leases & Checkpoints** *(Theme: `editorial-paper`)*
  - Bounded loops, idempotent tool calls, human-in-the-loop approvals, and crash recovery.
- **Ep 26 — AI Evals, Guardrails, Fine-Tuning vs RAG & Cloud FinOps** *(Theme: `circuit-obsidian`)*
  - Offline/online eval harnesses, prompt injection defenses, model-tier routing (small vs frontier), and unit-cost dashboards.

### Module 6 — Classic Real-World Case Studies (Ep 27–29)

- **Ep 27 — Case Study: Distributed Unique IDs (Snowflake) & High-Scale URL Shortener** *(Theme: `editorial-paper`)*
  - Clock skew, base62 encoding, read-heavy caching, and analytics click pipelines.
- **Ep 28 — Case Study: Global Chat, Presence & Delivery Receipts** *(Theme: `circuit-obsidian`)*
  - Stateful gateway fleet, fan-out for group chats, offline sync, and end-to-end ordering.
- **Ep 29 — Case Study: Geospatial Indexing & Real-Time Matching (Ride-Hailing / Delivery)** *(Theme: `editorial-paper`)*
  - Geohash / Quadtree / H3 hex grids, location ingestion bursts, and atomic driver-rider matching.

### Module 7 — Capstone (Ep 30)

- **Ep 30 — Capstone: Auditing & Fixing an AI-Designed Architecture (Full `PulsePay` Live Load Test)** *(Theme: `circuit-obsidian`)*
  - Taking an AI-generated architecture proposal, exposing 7 hidden production flaws, fixing them live in `pulsepay-sysdesign`, and running the final local benchmark.

---

## 4. Per-Episode Student Companion Kit (`pulsepay-sysdesign` on GitHub — Mandatory Every Episode)

Every episode automatically ships **all 6 deliverables** (no reminders needed; single Python-only repo at `https://github.com/uditaswal/pulsepay-sysdesign`, commits strictly under operator's git name with zero AI attribution):
1. **Python-only runnable code + `CHEATSHEET.md` (1-Page Architecture Cheat Sheet):** While on-screen snippets show Pseudocode/Python/JS, the GitHub repo stays strictly **Python** (`pulsepay/` + `ep-NN/`) with a 1-page trade-off, failure-mode & prompting cheat sheet.
2. **Runnable \$0 Local Benchmark (`load_test.py`) + Unit Tests (`test_epNN.py`):** Runs locally for \$0 (pure Python or 1–2 lightweight open-source containers) and outputs real latency, throughput & failover numbers. That exact stdout is rendered cleanly inside our vector `@term` scene (verified by `proofs.py`) — sharper than raster screenshots and 100% reproducible.
3. **2 "Audit This Buggy AI Architecture PR" Exercises (`pr-audit-1.md`, `pr-audit-2.md`):** Realistic AI-generated service/infra PRs with subtle distributed-systems traps (e.g., in-memory session dict behind a load balancer, unbounded DB connections, dual-write without outbox, retry loop without jitter).
4. **Interactive Quiz (`quiz.py` + `quizzes.json`):** 5-question CLI quiz in the GitHub folder + YouTube Studio quiz JSON.
5. **Curated Practice Problems (`PRACTICE.md` — LeetCode Design & Classic SD Prompts, linked in description):**
   - *Spoken & description framing:* **"Check the practice problems in the description. Getting a textbook diagram or working snippet is the easy part — any AI agent can draw a box-and-arrow answer in seconds. Use these prompts to test whether you can spot the real bottleneck, calculate P99 & cost, and audit the trade-offs an agent misses."**
6. **Companion Vertical Short (`config/tech-shorts/sd-epNN-*/`):** 45–55 s vertical Short matching that episode's theme (`editorial-paper` or `circuit-obsidian`), highlighting the episode's sharpest failure/benchmark hook and linking directly to the full video & GitHub repo.

### Curated Practice Map (LeetCode Design + System Design Prompts)

| Module | Episodes | Practice Problems (LeetCode / Classic SD) | Concept Tested |
| --- | --- | --- | --- |
| **1. Networking, Scaling & Traffic** | 01–05 | Design Hit Counter (#362), Logger Rate Limiter (#359), LRU Cache (#146), LFU Cache (#460), Design Load Balancer / API Gateway | Rate limiting, caching, tail latency |
| **2. Data, Storage & Consistency** | 06–11 | Design HashMap (#706), Time Based Key-Value Store (#981), Snapshot Array (#1146), Design Consistent Hashing Ring, Design Idempotent Payment Ledger | Sharding, versioning, idempotency, consensus |
| **3. Async Messaging & Streaming** | 12–16 | Design Task Scheduler / Delayed Job Queue, Moving Average from Data Stream (#346), Design Distributed Event Bus (Kafka-lite), Live Notification Fan-Out | Queues, outbox/CDC, streaming windows |
| **4. Media, Security & Ops** | 17–21 | Design Distributed File/Blob Storage (S3/CDN), Design Multi-Tenant Auth & Quota Service, Zero-Downtime Schema Migration Drill, Distributed Trace Collector | Object storage, multi-tenancy, observability |
| **5. AI Infrastructure & LLM Systems** | 22–26 | Design Multi-Provider LLM Gateway with Spend Caps, Design Hybrid RAG Search Engine, Prefix-Cached KV-Pool Simulator, Sandboxed AI Agent Runner | LLM routing, RAG freshness, GPU/KV sizing, evals |
| **6–7. Case Studies & Capstone** | 27–30 | Encode and Decode TinyURL (#535), Design Twitter (#355), Design WhatsApp / Chat & Presence, Design Uber / Geospatial Driver Matching | End-to-end trade-offs & live load auditing |

---

## 5. Recommended Cross-Series Publishing Cadence

**Alternate DSA and System Design (do NOT wait to finish all 34 DSA videos before starting System Design):**
- Suggested rhythm: **2–3 DSA episodes + 1 System Design episode** per week (or 1-for-1 alternating), each in its own dedicated playlist.
- **Why:** Alternating places `constellations` (DSA) beside `editorial-paper` / `circuit-obsidian` (System Design) on your channel grid from Week 1 — maximizing visual diversity for YouTube reviewers, capturing both students (DSA) and mid/senior engineers (System Design, higher RPM), and letting episodes cross-link (e.g., DSA LRU Cache ↔ System Design Caching at Scale).
