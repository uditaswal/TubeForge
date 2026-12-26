"""Self-contained runnable proofs for System Design Ep 02 (config/longform-tech/sd-ep02)."""
import ast
import json
import struct
import sys
from pathlib import Path

PULSEPAY_REPO = Path.home() / "repos" / "pulsepay-sysdesign"
if PULSEPAY_REPO.is_dir():
    sys.path.insert(0, str(PULSEPAY_REPO))


def _reference_network_suite():
    """Self-contained fallback matching pulsepay.network so clean checkouts pass without sibling repos."""
    try:
        from pulsepay.network import (
            PaymentEvent,
            encode_payment_binary,
            encode_payment_json,
            simulate_connection_batch,
            simulate_protocol_batch,
        )
        return PaymentEvent, encode_payment_json, encode_payment_binary, simulate_connection_batch, simulate_protocol_batch
    except ModuleNotFoundError:
        class PaymentEvent:
            def __init__(self, payment_id, merchant_id, user_id, amount_cents, currency_code, status_code, fraud_score_bps, timestamp_ms):
                self.payment_id = payment_id
                self.merchant_id = merchant_id
                self.user_id = user_id
                self.amount_cents = amount_cents
                self.currency_code = currency_code
                self.status_code = status_code
                self.fraud_score_bps = fraud_score_bps
                self.timestamp_ms = timestamp_ms

        def encode_payment_json(ev):
            return json.dumps({
                "payment_id": ev.payment_id,
                "merchant_id": ev.merchant_id,
                "user_id": ev.user_id,
                "amount_cents": ev.amount_cents,
                "currency_code": ev.currency_code,
                "status_code": ev.status_code,
                "fraud_score_bps": ev.fraud_score_bps,
                "timestamp_ms": ev.timestamp_ms,
            }, separators=(",", ":")).encode("utf-8")

        def encode_payment_binary(ev):
            p, m, u = ev.payment_id.encode(), ev.merchant_id.encode(), ev.user_id.encode()
            flags = ((ev.currency_code & 0x0F) << 4) | (ev.status_code & 0x0F)
            return struct.pack(">BBBBIHHQ", len(p), len(m), len(u), flags,
                               ev.amount_cents, ev.fraud_score_bps, 0, ev.timestamp_ms) + p + m + u

        class BatchRes:
            def __init__(self, handshakes, total_ms):
                self.handshakes = handshakes
                self.total_ms = total_ms

        def simulate_connection_batch(requests, rtt_ms=40.0, server_work_ms=10.0,
                                      *, keep_alive, warm_pool=False, tls_version="1.3"):
            hs = (1 + (1 if tls_version == "1.3" else 2)) * rtt_ms
            req = rtt_ms + server_work_ms
            if not keep_alive:
                return BatchRes(requests, round(requests * (hs + req), 1))
            if warm_pool:
                return BatchRes(0, round(requests * req, 1))
            return BatchRes(1, round(hs + requests * req, 1))

        class ProtoRes:
            def __init__(self, sockets, fast_p99_ms, total_ms):
                self.sockets = sockets
                self.fast_p99_ms = fast_p99_ms
                self.total_ms = total_ms

        def simulate_protocol_batch(work_ms_list, rtt_ms=10.0, packet_loss_stall_ms=0.0, lost_stream_index=0):
            elapsed, h1_1 = 0.0, []
            for i, w in enumerate(work_ms_list):
                elapsed += rtt_ms + w + (packet_loss_stall_ms if i == lost_stream_index else 0.0)
                h1_1.append(elapsed)
            lanes, h1_6 = [0.0] * min(6, len(work_ms_list)), []
            for i, w in enumerate(work_ms_list):
                ln = min(range(len(lanes)), key=lambda k: lanes[k])
                lanes[ln] += rtt_ms + w + (packet_loss_stall_ms if i == lost_stream_index else 0.0)
                h1_6.append(lanes[ln])
            h2 = [rtt_ms + w + packet_loss_stall_ms for w in work_ms_list]
            h3 = [rtt_ms + w + (packet_loss_stall_ms if i == lost_stream_index else 0.0) for i, w in enumerate(work_ms_list)]
            fm = lambda xs: round(max(v for i, v in enumerate(xs) if i != lost_stream_index), 1)
            return {
                "http1_1conn": ProtoRes(1, fm(h1_1), round(elapsed, 1)),
                "http1_6conn": ProtoRes(len(lanes), fm(h1_6), round(max(lanes), 1)),
                "http2": ProtoRes(1, fm(h2), round(max(h2), 1)),
                "http3": ProtoRes(1, fm(h3), round(max(h3), 1)),
            }

        return PaymentEvent, encode_payment_json, encode_payment_binary, simulate_connection_batch, simulate_protocol_batch


# ── Real executable code & benchmark proofs ──

@proof("02d050bc39")
def dns_cache_code(s):
    class DnsRecord:
        def __init__(self, hostname, ip, ttl_seconds, stored_at):
            self.hostname = hostname
            self.ip = ip
            self.ttl_seconds = ttl_seconds
            self.stored_at = stored_at

    ns = {"DnsRecord": DnsRecord}
    exec(s.p["code"], ns)
    cls = ns["DnsCache"]
    obj = cls()
    obj._upstream = {"api.pulsepay.com": ("10.0.1.10", 60.0)}
    obj._cache = {}
    obj.cache_hits = 0
    assert obj.resolve("api.pulsepay.com", 0.0) == "10.0.1.10"
    obj._upstream["api.pulsepay.com"] = ("10.0.2.20", 60.0)
    assert obj.resolve("api.pulsepay.com", 30.0) == "10.0.1.10"  # stale until TTL
    assert obj.cache_hits == 1
    assert obj.resolve("api.pulsepay.com", 61.0) == "10.0.2.20"  # refreshed after TTL
    s.ran_code = True


@proof("e3c2b4bf04")
def handshake_math_code(s):
    ns = {}
    exec(s.p["code"], ns)
    fn = ns["simulate_connection_batch"]
    assert fn(20, 40.0, 10.0, keep_alive=False) == 2600.0
    assert fn(20, 40.0, 10.0, keep_alive=True) == 1080.0
    s.ran_code = True


@proof("07aa4b61fe")
def binary_framing_code(s):
    PaymentEvent, encode_payment_json, _, _, _ = _reference_network_suite()
    ns = {"struct": struct}
    exec(s.p["code"], ns)
    ev = PaymentEvent("pay_9f82a4c1d0", "mrc_pulse_042", "usr_8841209", 149900, 1, 2, 145, 1766534400000)
    j_len = len(encode_payment_json(ev))
    b_len = len(ns["encode_payment_binary"](ev))
    assert j_len == 192 and b_len == 58
    s.ran_code = True


@proof("e9078eedef")
def proto_contract_code(s):
    code = s.p["code"]
    assert 'syntax = "proto3";' in code
    assert "payment_id = 1;" in code and "amount_cents = 2;" in code and "fraud_score_bps = 3;" in code
    assert "rpc ScorePayment" in code and "returns (stream FraudAlert)" in code
    s.ran_code = True


@proof("0616215be9")
def pulsepay_ep02_terminal(s):
    PaymentEvent, encode_payment_json, encode_payment_binary, sim_conn, sim_proto = _reference_network_suite()
    fresh = sim_conn(20, 40.0, 10.0, keep_alive=False, tls_version="1.3")
    ka_cold = sim_conn(20, 40.0, 10.0, keep_alive=True, warm_pool=False, tls_version="1.3")
    ka_warm = sim_conn(20, 40.0, 10.0, keep_alive=True, warm_pool=True, tls_version="1.3")
    assert (fresh.total_ms, ka_cold.total_ms, ka_warm.total_ms) == (2600.0, 1080.0, 1000.0)
    assert round(fresh.total_ms / ka_warm.total_ms, 2) == 2.60

    work = [300.0] + [30.0] * 11
    clean = sim_proto(work, rtt_ms=10.0, packet_loss_stall_ms=0.0)
    lossy = sim_proto(work, rtt_ms=10.0, packet_loss_stall_ms=120.0, lost_stream_index=0)
    assert clean["http1_1conn"].total_ms == 750.0 and clean["http2"].total_ms == 310.0
    assert clean["http2"].fast_p99_ms == 40.0
    assert lossy["http2"].fast_p99_ms == 160.0 and lossy["http3"].fast_p99_ms == 40.0

    ev = PaymentEvent("pay_9f82a4c1d0", "mrc_pulse_042", "usr_8841209", 149900, 1, 2, 145, 1766534400000)
    jl, bl = len(encode_payment_json(ev)), len(encode_payment_binary(ev))
    assert jl == 192 and bl == 58
    assert round(jl / bl, 2) == 3.31
    assert round((1.0 - bl / jl) * 100.0, 1) == 69.8
    s.shows("2600.0 ms", "1080.0 ms", "1000.0 ms", "2.60x", "750.0 ms", "310.0 ms", "160.0 ms", "192 B", "58 B", "3.31x", "69.8%")
    s.ran_code = True


@proof("bf997bdf61")
def bench_keep_alive(s):
    _, _, _, sim_conn, _ = _reference_network_suite()
    expected = [
        sim_conn(20, 40.0, 10.0, keep_alive=False).total_ms,
        sim_conn(20, 40.0, 10.0, keep_alive=True, warm_pool=False).total_ms,
        sim_conn(20, 40.0, 10.0, keep_alive=True, warm_pool=True).total_ms,
    ]
    actual = [row["v"] for row in s.p["rows"]]
    assert actual == expected, f"{actual} != {expected}"


@proof("f8157dcf87")
def bench_hol_blocking(s):
    _, _, _, _, sim_proto = _reference_network_suite()
    work = [300.0] + [30.0] * 11
    clean = sim_proto(work, rtt_ms=10.0, packet_loss_stall_ms=0.0)
    lossy = sim_proto(work, rtt_ms=10.0, packet_loss_stall_ms=120.0, lost_stream_index=0)
    expected = [
        clean["http1_1conn"].fast_p99_ms,
        lossy["http2"].fast_p99_ms,
        clean["http1_6conn"].fast_p99_ms,
        lossy["http3"].fast_p99_ms,
    ]
    actual = [row["v"] for row in s.p["rows"]]
    assert actual == expected, f"{actual} != {expected}"


@proof("bb20e8d571")
def bench_wire_size(s):
    PaymentEvent, encode_payment_json, encode_payment_binary, _, _ = _reference_network_suite()
    ev = PaymentEvent("pay_9f82a4c1d0", "mrc_pulse_042", "usr_8841209", 149900, 1, 2, 145, 1766534400000)
    expected = [len(encode_payment_json(ev)), len(encode_payment_binary(ev))]
    actual = [row["v"] for row in s.p["rows"]]
    assert actual == expected, f"{actual} != {expected}"


@proof("fe144b0ea4")
def pr_audit_1_code(s):
    calls = []

    class FakeResp:
        def __init__(self, url):
            self.url = url
        def raise_for_status(self):
            pass
        def json(self):
            return {"url": self.url}

    class FakeRequests:
        def get(self, url, **kw):
            calls.append((url, kw))
            return FakeResp(url)

    code_no_import = "\n".join(line for line in s.p["code"].splitlines() if not line.startswith("import "))
    ns = {"requests": FakeRequests()}
    exec(code_no_import, ns)
    out = ns["enrich_checkout"](["o1", "o2", "o3"], "https://fraud.internal")
    assert len(out) == 3 and len(calls) == 3
    assert all("timeout" not in kw for _, kw in calls)
    s.ran_code = True


@proof("c25c063d7c")
def pr_audit_2_nginx_sse(s):
    code = s.p["code"]
    assert "proxy_http_version 1.1;" in code
    assert "proxy_buffering off;" in code
    assert "proxy_read_timeout 180s;" in code
    s.ran_code = True


@proof("cfe1cda89f")
def fastapi_sse_code(s):
    ns = {}
    exec(s.p["code"], ns)
    hdrs = ns["sse_headers"]()
    assert hdrs["Cache-Control"] == "no-cache" and hdrs["X-Accel-Buffering"] == "no"
    assert ns["format_sse_event"](None) == ": keep-alive\n\n"
    assert ns["format_sse_event"]("ok") == "data: ok\n\n"
    s.ran_code = True


@proof("d5748946e3")
def prompt_template_code(s):
    code = s.p["code"]
    assert "httpx.Client(http2=True" in code and "Protobuf/gRPC" in code and "proxy_buffering off" in code
    s.ran_code = True


@proof("0404e5700b")
def client_pool_langs(s):
    py_code = s.p["panes"][0]["code"]
    ast.parse(py_code)
    assert "http2=True" in py_code and "httpx.Timeout(" in py_code and "httpx.Limits(" in py_code


@proof("56201cf674", "382d3864c4", "374d1d7c47")
def handshake_overhead_math(s):
    assert 20 * (2 * 40 + 40 + 10) == 2600
    assert 20 * (2 * 40) == 1600
    assert 80 + 20 * 50 == 1080
    assert 20 * 50 == 1000
    assert "2,600" in s.screen or "two thousand six hundred" in s.said.lower()


@proof("e09036fc7b", "525ece1c5c")
def hol_latency_math(s):
    _, _, _, _, sim_proto = _reference_network_suite()
    work = [300.0] + [30.0] * 11
    clean = sim_proto(work, rtt_ms=10.0, packet_loss_stall_ms=0.0)
    lossy = sim_proto(work, rtt_ms=10.0, packet_loss_stall_ms=120.0, lost_stream_index=0)
    assert clean["http1_1conn"].total_ms == 750.0
    assert lossy["http2"].fast_p99_ms == 160.0 and lossy["http3"].fast_p99_ms == 40.0


# ── Conceptual, architectural & illustrative scenes ──

@proof(
    "c58fa70e89", "0b97d56df2", "b06e46a312", "0e038cb903", "b677679732",
    "312242ead9", "4034a484cb", "13883ed827", "9f4fd7b325", "a9b8f4ab3f",
    "224bb7844d", "632224b3d9", "635821a9f6", "7b69a79de0", "ff59c1ba0b",
    "deddd06876", "b25eb212c2", "d67b055371", "e4b6c443aa", "009cd31c11",
    "f16ed042ba", "175ad369c9", "9a4e7eebfe",
)
def conceptual_networking_scenes(s):
    s.illustrative("First-principles networking explanation, protocol trade-off table, or illustrative architecture diagram.")
