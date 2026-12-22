"""Runnable proofs for System Design Ep 01 (config/longform-tech/sd-ep01)."""
import sys
from pathlib import Path

PULSEPAY_REPO = Path.home() / "repos" / "pulsepay-sysdesign"
if PULSEPAY_REPO.is_dir():
    sys.path.insert(0, str(PULSEPAY_REPO))


@proof("9bd15ecc34")
def cold_open_chat(s):
    s.illustrative("Illustrative 9:04 PM incident chat introducing the 4-server stateful 401 trap proven in c07.")


@proof("8359d6223f")
def title_overview(s):
    s.illustrative("Series title card referencing the 37-lesson overview video and 30-episode PulsePay series.")


@proof("8760693c0d")
def vertical_vs_horizontal_table(s):
    assert len(s.p["head"]) == 3 and len(s.p["rows"]) == 4
    s.illustrative("Conceptual comparison table of vertical vs horizontal scaling trade-offs.")


@proof("90ac2e2270")
def stateful_arch(s):
    # Prove that 3 out of 4 servers missing a local session causes ~75% 401 failures under round-robin.
    hits = [i % 4 == 0 for i in range(170)]
    miss_rate = 1.0 - (sum(hits) / len(hits))
    assert 0.74 <= miss_rate <= 0.76


@proof("a9f4e78302")
def stateless_langs(s):
    ns = {}
    exec(s.p["panes"][0]["code"], ns)
    assert ns["handle"]("r1", "tok1", {"tok1": "u1"}) == (True, "200_ok:r1")
    assert ns["handle"]("r2", "missing", {"tok1": "u1"}) == (False, "401_session_missing")


@proof("928a583890")
def l7_stateless_arch(s):
    assert 4 * 50 == 200 and 200 >= 170


@proof("29f2b41d8f")
def n_plus_1_code(s):
    ns = {}
    exec(s.p["code"], ns)
    fn = ns["servers_needed"]
    assert fn(170, 50, spare=1) == 5
    assert fn(200, 50, spare=1) == 5
    assert fn(50, 50, spare=0) == 1
    s.ran_code = True


@proof("a028b89a73")
def pulsepay_terminal_run(s):
    # Run the real PulsePay gateway simulation and verify all 4 terminal rows match exact measured output.
    from pulsepay.gateway import LoadBalancer, PaymentServer, servers_needed

    burst = 170
    assert servers_needed(burst, 50, 1) == 5

    def run_case(servers, shared, kill_after=None):
        lb = LoadBalancer(servers, shared_sessions=shared)
        ok = 0
        for i in range(burst):
            if kill_after is not None and i == kill_after:
                servers[0].healthy = False
            if lb.dispatch(f"r-{i}", "s1")[0]:
                ok += 1
        return ok

    ok1 = run_case([PaymentServer("a1", 50, local_sessions={"s1": "u"})], None)
    s2 = [PaymentServer(f"a{i}", 50) for i in range(4)]
    s2[0].local_sessions["s1"] = "u"
    ok2 = run_case(s2, None)
    ok3 = run_case([PaymentServer(f"a{i}", 50) for i in range(4)], {"s1": "u"}, kill_after=40)
    ok4 = run_case([PaymentServer(f"a{i}", 50) for i in range(5)], {"s1": "u"}, kill_after=40)
    assert (ok1, ok2, ok3, ok4) == (50, 43, 160, 170)
    s.ran_code = True


@proof("f4072935c6")
def pulsepay_bench_bars(s):
    expected = [round(50 / 170 * 100, 1), round(43 / 170 * 100, 1), round(160 / 170 * 100, 1), 100.0]
    actual = [row["v"] for row in s.p["rows"]]
    assert actual == expected, f"{actual} != {expected}"


@proof("4f8bbbc4e6")
def db_connection_pool_math(s):
    assert 20 * 15 == 300 and 300 > 100


@proof("745ba5d980")
def recap_steps(s):
    s.illustrative("Closing recap card pointing to pulsepay-sysdesign/ep-01 and Episode 2.")
