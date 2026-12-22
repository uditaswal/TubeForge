# Proofs for the system-design video (src/tubeforge/pipeline/longform_verify.py). One per scene that shows or says something
# checkable, keyed by the scene's content hash: edit the scene and its proof goes stale. A second hash is the earlier, wrong
# version of that scene, kept so the gate keeps rejecting it. `proof` is injected by the loader.
import sqlite3
import statistics
import tempfile
import threading
import time
from pathlib import Path


def two_at_once(fn):
    errors = []

    def call(name):
        try:
            fn(name)
        except Exception as error:
            errors.append(type(error).__name__)
    threads = [threading.Thread(target=call, args=(n,)) for n in "AB"]
    [t.start() for t in threads]
    [t.join(20) for t in threads]
    return errors


# ───── code on screen: run exactly what is shown ─────

@proof("48e07abd04", "807f75f262")
def stateless_handler(s):
    class Store(dict):
        set = dict.__setitem__

    class Request:
        user_id, item = 1, "chai"
    store = Store()
    handle = s.run()["handle"]
    assert handle(Request, store) == {"items": 1}, "a first-time guest has no cart yet"
    assert handle(Request, store) == {"items": 2}


@proof("385b8929e0")
def cache_aside(s):
    asked = []

    class DB:
        def query(self, item):
            asked.append(item)
            return 20
    get = s.run()["get_price"]
    cache = {}
    assert [get("chai", cache, DB()), get("chai", cache, DB())] == [20, 20] and asked == ["chai"]


@proof("255f657f04", "09303f14c5")
def last_room(s):
    path = Path(tempfile.mkdtemp()) / "rooms.db"
    db = sqlite3.connect(path)
    db.executescript("CREATE TABLE rooms(id, free); CREATE TABLE bookings(room, guest); INSERT INTO rooms VALUES (7, 1);")
    db.close()
    both_have_read = threading.Barrier(2, timeout=10)

    class Racing:                     # both guests read "1 free" before either writes
        def __init__(self):
            self.db = sqlite3.connect(path, timeout=10)

        def __enter__(self):
            return self.db.__enter__()

        def __exit__(self, *a):
            return self.db.__exit__(*a)

        def execute(self, sql, args=()):
            result = self.db.execute(sql, args)
            if sql.startswith("SELECT"):
                row = result.fetchone()
                both_have_read.wait()
                return type("Row", (), {"fetchone": lambda _: row})()
            return result

    class SoldOut(Exception):
        pass
    errors = two_at_once(lambda guest: s.run({"db": Racing(), "guest": guest, "SoldOut": SoldOut}))
    booked = sqlite3.connect(path).execute("SELECT count(*) FROM bookings").fetchone()[0]
    assert booked == 1 and errors == ["SoldOut"], f"one room, {booked} bookings (errors: {errors})"


@proof("c3aedf7081", "f1a8167c2d")
def optimistic_update(s):
    for someone_else_writes, expected in ((False, 0), (True, 1)):
        real = sqlite3.connect(":memory:")
        real.executescript("CREATE TABLE rooms(id, free, version); INSERT INTO rooms VALUES (7, 5, 1);")

        class DB:
            def execute(self, sql, args=()):
                result = real.execute(sql, args)
                if sql.startswith("SELECT") and someone_else_writes:
                    row = result.fetchone()
                    real.execute("UPDATE rooms SET version = version + 1")
                    return type("Row", (), {"fetchone": lambda _: row})()
                return result
        retries = []
        s.run({"db": DB(), "retry": lambda: retries.append(1)})
        assert len(retries) == expected
        assert real.execute("SELECT free FROM rooms").fetchone()[0] == (5 if someone_else_writes else 4)


@proof("18e80b2247")
def index_plan(s):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE guests(id, email)")
    shown = [line.get("out", "") for line in s.p["lines"] if line.get("out", "").startswith("->")]
    plans = []
    for line in s.code().splitlines():
        rows = eval(line, {"db": db, "e": "a@b"}).fetchall()
        if "EXPLAIN" in line:
            plans.append(rows[0][-1])
    assert plans == ["SCAN guests"]
    plans.append(db.execute("EXPLAIN QUERY PLAN SELECT * FROM guests WHERE email=?", ("a@b",)).fetchall()[0][-1])
    for plan, line in zip(plans, shown):
        assert plan.split(" (")[0] in line, f"SQLite says {plan!r}, the screen says {line!r}"
    s.run({"db": sqlite3.connect(":memory:").execute("CREATE TABLE guests(id, email)").connection, "e": "a@b"})


@proof("865d4114f5", "a3ef77edb6")
def idempotency(s):
    charges = []

    class Bank:
        def charge(self, card, amount):
            time.sleep(0.2)
            charges.append(amount)
            return "paid"

    class Store(dict):
        def __init__(self):
            super().__init__()
            self.mutex = threading.Lock()

        def lock(self, key):
            return self.mutex
    charge = s.run({"bank": Bank()})["charge"]
    store = Store()
    two_at_once(lambda _: charge("card", 100, "k1", store))
    charge("card", 100, "k1", store)
    assert charges == [100], f"the card was charged {len(charges)} times for one key"


@proof("05a36b43d9", "0f6b754605")
def backoff(s):
    slept = []

    class TransientError(Exception):
        pass

    class GaveUp(Exception):
        pass

    def job():
        raise TransientError
    send = s.run({"TransientError": TransientError, "GaveUp": GaveUp,
                  "time": type("T", (), {"sleep": staticmethod(slept.append)})})["send_with_retry"]
    try:
        send(job)
        raise AssertionError("never gave up")
    except GaveUp:
        pass
    assert slept == [1, 2, 4, 8], f"the screen and voice say 1, 2, 4, 8 and then give up; the code sleeps {slept}"


@proof("6ea80d2e17", "ec6d03d9ad")
def breaker(s):
    state = {"cooled": False}
    cls = s.run({"fallback": lambda: "fallback", "now": time.monotonic})["Breaker"]
    cls.open, cls.failures, cls.cooled_down = False, 0, lambda self: state["cooled"]
    b = cls()

    def sick():
        raise RuntimeError
    for _ in range(5):
        b.call(sick)
    assert b.open and b.call(lambda: "ok") == "fallback", "five failures must open it, and it must then fail fast"
    state["cooled"] = True
    assert b.call(lambda: "ok") == "ok"
    state["cooled"] = False
    assert b.call(lambda: "ok") == "ok", "after a successful trial the breaker must close again"


@proof("2a8d339360")
def token_bucket(s):
    cls = s.run()["Bucket"]
    cls.refill, cls.tokens = lambda self: None, 2
    b = cls()
    assert [b.allow(), b.allow(), b.allow()] == [True, True, False]


@proof("fee520d29d", "46ecf541a7")
def short_code(s):
    encode = s.run()["encode"]
    assert (encode(125), encode(0)) == ("21", "0") and 62 ** 7 > 3e12
    s.says("over three trillion")


# ───── figures: recompute them ─────

CHAI = [2] * 99 + [20]                       # 99 customers wait 2 minutes, one waits 20 (as narrated)


@proof("65e447f8b2", "d69026d2b9", "b46369e03f")
def chai_chart(s):
    ordered, mean = sorted(CHAI), statistics.mean(CHAI)
    real = {"Average": mean, "P50": ordered[49], "P95": ordered[94], "slowest": ordered[-1]}
    for row in s.p["rows"]:
        key = next(k for k in real if k in row["n"])
        assert abs(row["v"] - real[key]) < 0.05, f"chart says {row['n']} = {row['v']}; the data gives {real[key]:.2f}"
    if "two and a half" in s.said:
        assert abs(mean - 2.5) < 0.15, f"the voice says the average is two and a half minutes; it is {mean:.2f}"
    else:
        s.says("a little over two minutes")
        assert 2 < mean < 2.35


@proof("fa02cdb1de", "ef2237c095")
def chai_cards(s):
    s.shows(f"{statistics.mean(CHAI):.1f} minutes", "1 in 100 waits 20 minutes")


@proof("dc17395356", "46548d963b")
def zone_request(s):
    peak, per_pod, pods = 200, 50, 5
    survives = (pods - (pods + 1) // 2) * per_pod        # the bigger of two zones fails
    if "does not take us down" in s.screen:
        assert survives >= peak, f"losing a zone leaves {survives} requests a second, below the {peak} at peak"
    s.shows("200 requests per second", "50", "4")


@proof("0f056f608b")
def capacity_table(s):
    peak = 20_000 * 30 / 3600
    assert 165 < peak < 170 and -(-170 // 50) == 4 and (5 - 1) * 50 >= peak
    s.shows("about 170", "4, plus 1 spare")


@proof("1f605f41c4")
def infra_chat(s):
    assert -(-170 // 50) + 1 == 5
    s.shows("170", "50", "5 across two zones")


@proof("f62af4d158")
def latency(s):
    assert [r["v"] for r in s.p["rows"]] == [1, 20_000 / 100, 500_000 / 100]
    s.sourced("rule-of-thumb-latency-numbers", "about 100 ns")


# ───── outside facts: each needs its source in research.md ─────

@proof("db4e9cd132")
def outages(s):
    s.sourced("faa-notam-statement", "crowdstrike.com", "aws.amazon.com/message/101925", "sre.google/workbook/postmortem-analysis",
              "68% combined")


@proof("1118a1970e")
def formats(s):
    s.sourced("81 bytes as compact JSON, 33 bytes as Protocol Buffers, and 32 bytes as Avro")


@proof("a183cbf4d7")
def gitlab(s):
    s.sourced("about.gitlab.com/blog/postmortem-of-database-outage", "six-hour-old")


@proof("53245e7b3f")
def acid(s):
    s.sourced("haerder83.pdf")


# ───── invented examples and advice: nothing outside to check, and the report says so ─────

def invented(reason):
    return lambda s: s.illustrative(reason)


proof("142ba1c062")(invented("an invented chat, labelled illustrative on screen"))
proof("caf989461a")(invented("opinion about what changed; no figure"))
proof("9eda9afde4")(invented("definitions with a made-up hotel example"))
proof("a0e2d09a97", "acd8f3c0ef")(invented("example rollout percentages, offered as advice"))
proof("b85bc80cb6", "3beac500f2", "50043b761d")(invented("made-up traffic figures that illustrate a failure"))
proof("732acd6c05")(invented("picture of reading every page against jumping to one"))
proof("cf676cdd3c")(invented("the CAP trade-off as design reasoning, no figure"))
proof("a9390ec317", "3df0f13d57", "080973185c")(invented("example values in advice (5 minutes, a million rows, floor 2, ceiling 20)"))
proof("6d3100c8d8")(invented("the narration's own example limit of ten requests a minute"))
proof("fcd13e906b", "6a6dacd5df", "34263c934c", "c83e19451c")(invented("method and invented example numbers, no outside fact"))
proof("6e598bed34")(invented("the charge-once claim rests on the idempotency code proof above"))
