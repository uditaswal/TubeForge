---
description: "DNS TTL failover traps, TCP+TLS 1.3 handshake math vs HTTP Keep-Alive, HTTP/2 TCP head-of-line blocking vs HTTP/3 QUIC, gRPC binary wire size, and Nginx SSE streaming fixes."
---

Your Python checkout handler executes its business logic in 10 milliseconds. Yet calling an internal fraud service 20 times in a row stalls checkout for **2.6 seconds** in production.

The culprit is not Python. It is the network stack underneath your HTTP client: DNS caching and TTL failover rules, repeated TCP and TLS handshakes, head-of-line blocking under packet loss, verbose JSON wire framing, and reverse-proxy buffering defaults that silently swallow streaming AI tokens.

This guide works through every networking layer a backend and AI systems engineer needs from first principles, grounded in the verified pure-Python benchmarks in **PulsePay Ep 02**.

## Prerequisites

- Familiarity with calling HTTP APIs from Python or JavaScript and running services behind a reverse proxy.
- Understanding of stateless servers and load balancers (covered in Episode 1).

## 1. DNS Resolution and the TTL Failover Trap

Before a single byte of HTTP can travel, your client must translate `api.pulsepay.com` into an IP address through a hierarchical cache chain:

```mermaid
flowchart LR
    B[Browser / OS Cache] -->|miss| R[Recursive Resolver]
    R -->|miss| Root["Root (.)"]
    Root --> TLD["TLD (.com)"]
    TLD --> Auth[Authoritative Nameserver]
    Auth -->|IP + TTL| R
    R -->|cached IP| B
```

Every DNS answer carries a **TTL (Time To Live)** telling resolvers how long they may cache the IP without asking the authoritative nameserver again:

```python
class DnsCache:
    def resolve(self, hostname: str, now_s: float) -> str:
        rec = self._cache.get(hostname)
        if rec is not None and now_s < rec.stored_at + rec.ttl_seconds:
            self.cache_hits += 1
            return rec.ip
        ip, ttl = self._upstream[hostname]
        self._cache[hostname] = DnsRecord(hostname, ip, ttl, now_s)
        return ip
```

DNS is a **pull-based cache with no push invalidation**. If you set a 24-hour TTL to save DNS lookup volume and your primary region goes down, resolvers keep routing customers to the dead IP for up to 24 hours.

- **Trade-off:** Short TTLs (30–60 s) accelerate regional failover at the cost of slightly higher DNS QPS; long TTLs reduce lookup traffic but freeze failover.
- **Hidden client bug:** Long-running clients (especially older JVM defaults or naive in-process connection pools) can cache an IP forever, ignoring TTL updates unless connection max-age or DNS refresh is configured.

## 2. TCP + TLS 1.3 Handshakes vs. HTTP Keep-Alive

Establishing a brand-new HTTPS connection over a `40 ms` round-trip-time (RTT) link requires multiple round trips before any response comes back:

1. **TCP 3-way handshake** (`SYN` → `SYN-ACK` → `ACK`): `1 RTT` (`40 ms`)
2. **TLS 1.3 handshake** (key exchange + certificate): `1 RTT` (`40 ms`; TLS 1.2 costs `2 RTT`)
3. **HTTP request + server work (`10 ms`) + response**: `1 RTT + 10 ms` (`50 ms`)

One fresh HTTPS call therefore takes `40 + 40 + 40 + 10 = 130 ms`. Calling bare `requests.get()` inside a loop of **20 sequential calls** pays the handshake toll 20 times:

```python
def simulate_connection_batch(
    requests: int,
    rtt_ms: float = 40.0,
    server_work_ms: float = 10.0,
    *,
    keep_alive: bool,
) -> float:
    handshake_ms = 2.0 * rtt_ms  # 1 RTT TCP + 1 RTT TLS 1.3
    req_ms = rtt_ms + server_work_ms
    if not keep_alive:
        return round(requests * (handshake_ms + req_ms), 1)
    return round(handshake_ms + requests * req_ms, 1)

assert simulate_connection_batch(20, 40.0, 10.0, keep_alive=False) == 2600.0
assert simulate_connection_batch(20, 40.0, 10.0, keep_alive=True) == 1080.0
```

| Connection Strategy (20 calls, 40 ms RTT, 10 ms work) | Handshakes | Total Latency | Speedup vs. Fresh |
| --- | --- | --- | --- |
| Fresh TCP + TLS 1.3 per call (bare `requests.get()`) | 20 | 2,600.0 ms | 1.00x |
| HTTP Keep-Alive (cold start — 1 initial handshake) | 1 | 1,080.0 ms | 2.41x |
| HTTP Keep-Alive (warm connection pool) | 0 | 1,000.0 ms | 2.60x |

Reusing a shared `requests.Session()` or `httpx.Client(http2=True, limits=..., timeout=...)` eliminates `1,600 ms` of pure handshake waste, prevents ephemeral port exhaustion (`TIME_WAIT` socket buildup), and guarantees every call enforces explicit `(connect, read)` timeouts.

## 3. HTTP/1.1 vs. HTTP/2 vs. HTTP/3 (QUIC)

Even with Keep-Alive enabled, how requests share a connection determines tail latency under slow responses or packet loss.

Consider a batch of **12 requests** over a `10 ms` RTT link: stream 0 takes `300 ms` on the server, while streams 1–11 each take `30 ms`:

| Protocol | Transport | Clean Network (Total) | Clean Fast-Stream P99 | Under 120 ms Packet Loss (Stream 0) |
| --- | --- | --- | --- | --- |
| **HTTP/1.1 (1 conn)** | TCP | 750.0 ms | 750.0 ms | Application + TCP HoL blocking |
| **HTTP/1.1 (6 conns)** | 6x TCP | ~310.0 ms | 120.0 ms | 6x handshake and socket cost |
| **HTTP/2 (1 conn)** | TCP | 310.0 ms | 40.0 ms | **160.0 ms** (TCP HoL stalls ALL streams!) |
| **HTTP/3 (QUIC)** | UDP | 310.0 ms | 40.0 ms | **40.0 ms** (independent streams!) |

Why does HTTP/2 stall every fast stream from `40 ms` to `160 ms` when a single packet on stream 0 drops? Because HTTP/2 multiplexes binary frames inside **one TCP byte stream**. TCP guarantees strict in-order byte delivery across the entire socket, so the OS kernel holds bytes for streams 1–11 in the receive buffer until stream 0's missing TCP segment is retransmitted.

**HTTP/3** replaces TCP with **QUIC over UDP**, giving each stream independent delivery and loss recovery plus connection migration (surviving a phone switching from Wi-Fi to 5G without redoing handshakes).

::lab{id="sd-ep02-networking-bench"}

## 4. REST (JSON) vs. gRPC (Protobuf) vs. GraphQL

Choosing an API protocol depends on whether traffic is **North-South** (external browsers, mobile apps, third-party webhooks entering through your edge) or **East-West** (high-frequency internal microservice-to-microservice RPCs):

- **REST + JSON:** Human-readable, trivially debuggable with `curl`, cache-friendly on HTTP GET, ideal for public North-South APIs. Its cost is repeating every field name on every message.
- **gRPC + Protobuf over HTTP/2:** Compact binary wire framing, typed `.proto` contracts, code-generated clients, and native unary/server/bidirectional streaming — ideal for East-West calls.
- **GraphQL:** Useful as a Backend-for-Frontend (BFF) when clients need flexible field selection across nested graphs, but watch out for N+1 resolver queries and lost HTTP GET caching.

In the PulsePay Ep 02 wire-size proof (`ep-02/load_test.py`), encoding a single `PaymentEvent` (`payment_id`, `merchant_id`, `user_id`, `amount_cents`, `currency_code`, `status_code`, `fraud_score_bps`, `timestamp_ms`):

```python
import struct


def encode_payment_binary(ev) -> bytes:
    p, m, u = ev.payment_id.encode(), ev.merchant_id.encode(), ev.user_id.encode()
    flags = ((ev.currency_code & 0x0F) << 4) | (ev.status_code & 0x0F)
    return struct.pack(
        ">BBBBIHHQ",
        len(p), len(m), len(u), flags,
        ev.amount_cents, ev.fraud_score_bps, 0, ev.timestamp_ms,
    ) + p + m + u
```

- **JSON payload:** `192 bytes`
- **Binary Protobuf-style payload:** `58 bytes` (**3.31x smaller**, **69.8% bandwidth reduction**)

## 5. Reverse Proxies, API Gateways, and AI Streaming (SSE) Traps

An edge **API Gateway / Reverse Proxy** terminates TLS once, enforces auth and rate limits, and routes public REST/SSE requests to internal gRPC microservices.

In AI applications, LLM token streaming to browsers usually runs over **Server-Sent Events (`text/event-stream`)**. A stream that looks instant on `localhost` routinely breaks behind default Nginx configs for two reasons:

1. **`proxy_buffering on` (default):** Nginx buffers small SSE chunks until a buffer page fills, so the user stares at a blank screen for 30+ seconds and then gets a wall of text all at once.
2. **`proxy_read_timeout 60s` (default):** Slow reasoning models that pause longer than 60 seconds before emitting the first token get killed with `504 Gateway Timeout`.

Fix both at the proxy and the application layer:

```nginx
location /v1/ai/explain {
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_read_timeout 180s;
    proxy_pass http://pulsepay_ai;
}
```

```python
def sse_headers() -> dict[str, str]:
    return {
        "Content-Type": "text/event-stream",
        "Cache-Control": "no-cache",
        "X-Accel-Buffering": "no",
    }


def format_sse_event(token: str | None) -> str:
    if token is None:
        return ": keep-alive\n\n"
    return f"data: {token}\n\n"
```

Emit `: keep-alive\n\n` comment heartbeats every ~15 seconds so intermediate proxies and load balancers never drop an active reasoning stream as idle.

## 6. Common Networking Mistakes to Catch in Code Review

- **Bare `requests.get(url)` inside loops without a session or timeout:** Pays full TCP+TLS handshakes per call, leaks sockets into `TIME_WAIT`, and can hang worker threads indefinitely when a downstream dependency stalls.
- **Ignoring HTTP/2 TCP HoL on mobile edges:** Terminate client traffic with HTTP/3 (QUIC) at your CDN/edge while keeping HTTP/2 + gRPC inside the low-loss datacenter.
- **Forgetting SSE proxy headers:** Always test streaming endpoints behind the actual reverse proxy, not just `localhost`.

## Practice Quiz

::quiz{id="sd-ep02-networking-quiz"}

## Companion Code & Practice

- Companion GitHub folder (`ep-02/` — `load_test.py`, `CHEATSHEET.md`, `LEETCODE.md`, `pr-audit-1.md`, `pr-audit-2.md`, `quiz.py`, `test_ep02.py`): https://github.com/uditaswal/pulsepay-sysdesign/tree/main/ep-02
- Practice problems:
  - [Logger Rate Limiter (LeetCode #359)](https://leetcode.com/problems/logger-rate-limiter/)
  - [Design Hit Counter (LeetCode #362)](https://leetcode.com/problems/design-hit-counter/)
  - [Design HashMap (LeetCode #706)](https://leetcode.com/problems/design-hashmap/)
  - [LRU Cache (LeetCode #146)](https://leetcode.com/problems/lru-cache/)
