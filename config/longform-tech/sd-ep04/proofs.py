"""Proofs for System Design Ep 04: on-screen code is executed, figures are recomputed, pictures are marked illustrative."""
def run(s):
    """Execute exactly the code shown on screen."""
    space = {}
    exec(compile(s.p["code"], f"<on-screen {s.beat.chapter}>", "exec"), space)
    s.ran_code = True
    return space


@proof("39e19059d6", "c86d9f81ab", "ec37d3750f", "cb5d4c6817", "aff5cff4af", "ed8e3cc82b", "02e737bd1a", "3aac0b1418", "97da375bca",
       "ae758d85bf", "4c463e1d87", "64db39563b", "db57fa65bc", "66479424ae", "5efe6247f8", "8662bdc4bd", "d973f24847", "c0d5299bae",
       "f55097748e", "a979a536e6", "71b2002a70", "d5228c582a", "6556ab52ea")
def picture(s): s.illustrative("teaching picture or plain design advice with an invented example, no outside figure")


@proof("3eda3a1946")
def average(s):
    assert (90 * 1 + 10 * 20) / 100 == 2.9
    s.shows("2.9 ms")
    s.illustrative("1 ms and 20 ms are invented round figures used to show the arithmetic")


@proof("354c496a93")
def database_work(s):
    assert [round(100 * (1 - h)) for h in (0.99, 0.90, 0.0)] == [1, 10, 100] == [i["value"] for i in s.p["items"]]


@proof("ee8f6b98f5")
def sizing(s):
    assert 100_000 * 2_000 == 200_000_000
    s.shows("200 MB")


@proof("09da6ea094", "e0ef689ab8", "0575fff2ef", "6636ea78d1", "5f87dd28a3")
def walk(s):
    """Each trace is the step list of behaviour the code proofs below execute."""
    assert [step["line"] for step in s.p["steps"]] == sorted(step["line"] for step in s.p["steps"])
    s.illustrative("step-by-step picture of behaviour that the runnable proofs in this file check")


@proof("d0898d9ca4")
def cache_aside(s):
    space = run(s)
    assert space["reads"] == ["p1"] and space["cache"] == {"p1": "Keyboard"}


@proof("e79ffbd9ed")
def etag(s):
    space = run(s)
    assert space["first"][0] == 200 and space["second"][:2] == (304, b"") and space["changed"][:2] == (200, b"price: 120")


@proof("5c6177d8d3")
def ttl(s):
    space = run(s)
    assert space["fresh"] == 100 and space["gone"] is None


@proof("f141210cc9")
def lru(s):
    assert list(run(s)["c"].data) == ["A", "C"]


@proof("1b91a35346")
def stampede_size(s):
    assert [i["value"] for i in s.p["items"]] == [1, 500]
    s.illustrative("500 waiting requests is an invented figure; single_flight.py is run with 500 callers")


@proof("4863d50f63")
def single_flight(s):
    space = run(s)
    assert space["answers"] == ["Keyboard"] * 500 and space["reads"] == ["p1"]


@proof("de83a3580b")
def jitter(s):
    space = run(s)
    assert space["worst_second"](space["plain"]) == 1000 and space["worst_second"](space["spread"]) < 50


@proof("649bf42998")
def guard(s):
    assert run(s)["results"] == [True, True, False, False, False]


@proof("61722eaa48")
def negative(s):
    space = run(s)
    assert space["reads"] == ["p999"] and space["get"]("p999") is None


@proof("9ba190ed22")
def counter(s):
    space = run(s)
    assert space["saved"] == {"p1": 1000} and space["writes"] == ["p1"] and not space["pending"]


# ---- sharding, time limits, incident and testing chapters ----


@proof("76d5cee02f", "9148a47512", "fa01c58cbd", "81ef4d3744")
def sharding_pictures(s): s.illustrative("picture of behaviour that ring.py checks, or an invented example of choosing a limit")


@proof("2f0e32f2e5")
def incident(s): s.illustrative("an invented incident, said to be invented on screen audio")


@proof("c5a8fb6c80")
def ring(s):
    space = run(s)
    assert space["by_modulo"] > 0.7 and 0.12 < space["by_ring"] < 0.28


@proof("a6e74b3867")
def crowd_test(s):
    assert run(s)["reads"] == ["p1"]


@proof("252b32635b", "8b628b92e7")
def recap(s): s.illustrative("an invented quiz question; the figures are examples, not measurements")


@proof("9ffe07ec4d")
def drill(s): s.illustrative("a picture for what the crowd test does")
