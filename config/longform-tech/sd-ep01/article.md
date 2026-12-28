---
description: "Why scaling a stateful server from 1 to 4 replicas breaks 75% of checkouts — and how stateless architecture, L4/L7 load balancing, N+1 sizing, and PgBouncer fix it."
---

A single checkout server handles 50 requests per second cleanly. Traffic grows to 170 requests per second, so you spin up four replicas behind a round-robin load balancer. Instead of quadrupling throughput, 75% of customer checkouts immediately fail with `401 Unauthorized`.

Adding servers did not fail because load balancing is broken. It failed because scaling out exposes hidden state, changes how capacity must be sized for node failures, and multiplies downstream pressure on your database connection pool.

This guide walks through the first real scaling jump — taking an illustrative Python checkout service (**PulsePay**) from 1 server to a resilient stateless fleet — using runnable formulas and verified numbers from the companion repository.

## Prerequisites

- Basic comfort with HTTP request/response flows, status codes (`200`, `401`, `503`), and relational databases.
- Familiarity with reading short Python functions and simple algebra.

## 1. Vertical vs. Horizontal Scaling

When a single server hits saturation, there are two ways to add capacity:

| Dimension | Vertical Scaling (Scale Up) | Horizontal Scaling (Scale Out) |
| --- | --- | --- |
| Mechanism | Bigger CPU, RAM, or faster disk on one host | More stateless app servers behind a load balancer |
| Code changes | Almost none | Requires externalized state and health checks |
| Failure mode | Single Point of Failure (SPOF) — one hardware fault takes everything down | Survives losing a replica without downtime |
| Ceiling | Hard hardware and cost wall | Scales smoothly until a shared downstream store bottlenecks |

Vertical scaling is often the right first move when a team is small and a single beefy database or monolith has headroom. You move to horizontal scaling when you need **fault tolerance** (no single box can take checkout offline) or throughput beyond one machine.

## 2. Why Stateful Servers Break Behind a Load Balancer

Suppose `api-1` stores logged-in user sessions in an in-memory Python `dict`. On one server, every request lands on `api-1` and finds the session.

Now place four replicas (`api-1` through `api-4`) behind a round-robin load balancer. The user logs in on `api-1`, so only `api-1` holds `sess-user-42`. On the next 170 requests, round-robin sends roughly one quarter to `api-1` and three quarters to `api-2`, `api-3`, and `api-4`:

```mermaid
flowchart LR
    U[Client with session token] --> LB[Round-Robin Load Balancer]
    LB -->|25% hit| A1["api-1 (has local dict)"]
    LB -->|25% 401| A2["api-2 (empty dict)"]
    LB -->|25% 401| A3["api-3 (empty dict)"]
    LB -->|25% 401| A4["api-4 (empty dict)"]
```

In the PulsePay local benchmark (`ep-01/load_test.py`) with a 170 RPS burst, a 4-server stateful cluster succeeds on only **43 of 170 requests (25.3%)** — worse than the single server capped at **50 of 170 (29.4%)**.

### The Stateless Rule

Move session state, shopping carts, and rate-limit counters out of process memory into a shared store such as Redis or PostgreSQL so **any replica can handle any request**:

```python
def handle(request_id: str, session_token: str, shared_sessions: dict[str, str]) -> tuple[bool, str]:
    if session_token not in shared_sessions:
        return False, "401_session_missing"
    return True, f"200_ok:{request_id}"
```

Sticky sessions (pinning a user IP or cookie to one server) are a fragile workaround, not a true fix: if that pinned node restarts or deploys, every pinned customer still loses their session, and uneven traffic creates hot replicas.

## 3. L4 vs. L7 Load Balancers and Health Checks

A load balancer sits in front of your stateless fleet and routes requests only to healthy replicas:

- **L4 (Transport layer — TCP/UDP):** Routes using IP addresses and ports without decrypting or parsing HTTP. Ultra-low overhead, blind to URL paths and headers.
- **L7 (Application layer — HTTP/HTTPS):** Terminates TLS, inspects URL paths, headers, and cookies, routes `/v1/payments` differently from `/static`, and speaks HTTP status codes for health checks.

Pair L7 routing with explicit liveness and readiness probes:

```python
shutting_down = False


def livez() -> tuple[int, str]:
    return 200, "alive"


def healthz(db_ok: bool, redis_ok: bool) -> tuple[int, str]:
    if shutting_down or not (db_ok and redis_ok):
        return 503, "not_ready"
    return 200, "ready"
```

Keep readiness checks lightweight: verify connectivity to critical dependencies (and flip `shutting_down = True` on `SIGTERM` to drain in-flight requests cleanly), but never run heavy full-table SQL scans inside `/healthz` or your load balancer's probe interval will DDoS your own database.

An example Nginx L7 upstream block uses `least_conn` and passive failure thresholds:

```nginx
upstream pulsepay_api {
    least_conn;
    server api-1:8000 max_fails=3 fail_timeout=10s;
    server api-2:8000 max_fails=3 fail_timeout=10s;
    server api-3:8000 max_fails=3 fail_timeout=10s;
}

server {
    location / {
        proxy_pass http://pulsepay_api;
    }
}
```

::lab{id="sd-ep01-scaling-roadmap-lb"}

## 4. N+1 Capacity Planning and Little's Law

Each worker handles requests over some service time $W$. By Little's Law, the steady-state active workers required for arrival rate $\lambda$ is:

$$
L = \lambda \times W
$$

```python
def active_workers(arrival_rps: float, service_time_s: float) -> float:
    return arrival_rps * service_time_s

# 50 RPS at 20 ms -> 1.0 active worker
# 50 RPS at 500 ms -> 25.0 active workers (same traffic, 25x concurrency!)
```

When sizing replicas for a peak burst of `170 RPS` where each stateless server safely serves `50 RPS`:

$$
\text{servers\_needed} = \left\lceil \frac{\text{peak\_rps}}{\text{per\_server\_rps}} \right\rceil + \text{spare}
$$

```python
import math


def servers_needed(peak_rps: int, cap_per_server: int, spare: int = 1) -> int:
    return math.ceil(peak_rps / cap_per_server) + spare

assert servers_needed(170, 50, spare=1) == 5
```

Why provision **5 servers (`N + 1`)** instead of 4? Run the four scenarios in `ep-01/load_test.py` against a 170 RPS burst (killing `api-1` after request 40 in scenarios 3 and 4):

| Architecture | Requests Succeeded | Success Rate | Failure Mode |
| --- | --- | --- | --- |
| 1 server (`1 x 50 RPS`) | 50 / 170 | 29.4% | Capacity ceiling (`503`) |
| 4 stateful servers (local session dict) | 43 / 170 | 25.3% | Session misses (`401`) on `api-2..4` |
| 4 stateless servers + 1 node crash | 160 / 170 | 94.1% | Remaining 3 servers cap at 150 RPS |
| 5 stateless servers (`N+1`) + 1 node crash | 170 / 170 | 100.0% | Remaining 4 servers sustain 200 RPS |

::lab{id="sd-ep01-scaling-roadmap-bench"}

## 5. The Hidden Bottleneck: Database Connection-Pool Exhaustion

Making app servers stateless removes the first scaling ceiling and immediately exposes the next one: **your database's `max_connections` limit**.

Suppose PostgreSQL is configured with its default `max_connections = 100`. You scale from 2 stateless API servers to **20 API servers**, and each server opens an ORM pool of **15 connections**:

$$
20 \text{ replicas} \times 15 \text{ connections} = 300 \text{ connections} > 100
$$

Scaling the stateless tier 10x just crashed PostgreSQL with cascading `500` errors. Even worse, opening a brand-new `psycopg2.connect(...)` per HTTP request adds TCP + authentication overhead on every checkout and burns through connections even faster.

Two fixes work together:

1. **Bound per-replica pools:** Cap `pool_size` and `max_overflow` explicitly based on your replica count.
2. **Place a transaction-mode connection pooler (PgBouncer or RDS Proxy) in front of PostgreSQL:** Multiplex hundreds of short-lived client connections from 20 app servers onto a calm, bounded pool of ~20 real backend PostgreSQL connections.

## 6. Common Mistakes and AI PR Audit Checklist

When reviewing scaling PRs (especially AI-generated scaffolding), look for four silent traps:

- **In-memory caches or sessions inside app processes:** Any global `dict` storing auth tokens, carts, or rate limits breaks the moment replica count exceeds 1.
- **Unbounded DB pools or per-request `connect()` calls:** Verify connection budgets across the *maximum* autoscaled replica count, not just local dev.
- **Missing graceful shutdown (`SIGTERM`):** Killing pods before marking `/healthz` unhealthy drops in-flight payment requests during every deploy.
- **Sizing to `N` instead of `N + 1`:** A single rolling deploy or node fault during peak immediately triggers `503`s if there is zero spare headroom.

## Practice Quiz

Test your scaling, load-balancing, and connection-pool intuition:

::quiz{id="sd-ep01-scaling-roadmap-quiz"}

## Companion Code & Practice

- Companion GitHub folder (`ep-01/` — `load_test.py`, `CHEATSHEET.md`, `PRACTICE.md`, `pr-audit-1.md`, `pr-audit-2.md`, `quiz.py`, `test_ep01.py`): https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-01
- Practice problems:
  - [Design Hit Counter (LeetCode #362)](https://leetcode.com/problems/design-hit-counter/)
  - [Logger Rate Limiter (LeetCode #359)](https://leetcode.com/problems/logger-rate-limiter/)
  - [LRU Cache (LeetCode #146)](https://leetcode.com/problems/lru-cache/)
