# System Design for the AI Era — Complete 30-Episode Series Plan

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

1. **Zero Cookie-Cutter Slideshows (`longform_verify.check_visual_variety`):**
   - Plain text cards (`@bullets`, `@steps`, `@compare`) stay **≤ 35%** of scenes.
   - Every episode uses **≥ 4 distinct scene kinds** (`@arch` live pulse diagrams, `@code`/`@langs`, `@bench`/`@bars`/`@table` with real measured latency/throughput numbers, `@term` runnable Docker/load-test outputs, `@chat` incident post-mortems).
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
