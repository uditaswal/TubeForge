"""Proofs for System Design Ep 03: every figure is recomputed, outside facts are listed in research.md."""
LATENCY = "https://gist.github.com/jboner/2841832"
TAIL = "https://research.google/pubs/the-tail-at-scale/"
LITTLE = "https://en.wikipedia.org/wiki/Little%27s_law"
PRICE = "https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSDataTransfer/current/us-east-1/index.json"
TIMES = [90, 100, 100, 110, 110, 120, 120, 130, 140, 3000]


@proof("5ea7e857ba", "e010563cd4", "0be6e90c10", "9f11fe7b23", "9ca791c6a1", "baf1a5fe66", "c40d368ff6", "5f648efeef", "c1ab60364b")
def story(s): s.illustrative("invented opening example; the narration makes no outside claim")
@proof("ba83b18217", "2807bf364f", "634e7d6dfd", "61a19742f8", "965d73801d", "459172dfed", "d947e50017", "a8f5431124", "69a85a8ee1", "5f803cfd68")
def advice(s): s.illustrative("plain engineering advice with an everyday picture, no figure to check")
@proof("22145fda59")
def stretch(s): s.shows("1 nanosecond", "1 second")   # a change of units, nothing outside to check


@proof("0a5c713095")
def ladder_near(s):
    s.sourced(LATENCY)
    assert 0.5 * 1 == 0.5 and 100 < 120          # L1 0.5 ns -> half a second; memory 100 ns -> under two minutes
    s.shows("½ second", "under 2 minutes")


@proof("a926eff976")
def ladder_far(s):
    s.sourced(LATENCY)
    stretched = {"ssd": 16_000 / 3600, "dc": 500_000 / 86400, "wan": 150_000_000 / (86400 * 365.25)}
    assert 4 < stretched["ssd"] < 5 and 5.5 < stretched["dc"] < 6 and 4.7 < stretched["wan"] < 5


@proof("4a70293660")
def trips(s):
    s.illustrative("round-trip times are invented round figures: 0.5 ms in a building, 150 ms across an ocean")
    assert 20 * 0.5 == 10 and 20 * 150 == 3000


@proof("b77856718b")
def parallel(s):
    assert 4 * 10 == 40
    s.shows("40 ms", "about 10 ms")


@proof("3c64ad0ccb")
def restaurant(s):
    assert abs((98 * 0.1 + 2 * 5) / 100 - 0.198) < 1e-9
    s.illustrative("invented restaurant: 98 tables at 0.1 s and 2 at 5 s")


@proof("51dbe8d452")
def lineup(s):
    ordered = [0.1] * 98 + [5] * 2
    assert ordered[49] == 0.1 and ordered[98] == 5
    assert [row["value"] for row in s.p["data"]] == [0.1, 5]


@proof("db7ac5d5a4")
def p99_means(s):
    ordered = [0.1] * 98 + [5] * 2
    assert sum(v <= ordered[98] for v in ordered) >= 99
    s.shows("P99")


@proof("3434ae9957")
def million(s):
    assert 1_000_000 * 0.01 == 10_000
    s.shows("10,000")


@proof("01d9d019ee")
def ten_list(s):
    assert [row["value"] for row in s.p["data"]] == sorted(TIMES)


@proof("81e327b661")
def ten_mean(s):
    assert sum(TIMES) == 4020 and sum(TIMES) / 10 == 402 and sum(t < 402 for t in TIMES) == 9 and 7 <= 3000 / 402 < 8
    s.shows("4,020 ms", "402 ms")


@proof("4a4097b263")
def ten_median(s):
    assert (sorted(TIMES)[4] + sorted(TIMES)[5]) / 2 == 115
    s.shows("median 115 ms")


@proof("86bea67bc8")
def histogram(s):
    assert sum(row["value"] for row in s.p["data"]) == 100
    s.illustrative("invented bucket counts that add up to 100")


@proof("9aa2182611")
def guess(s):
    s.sourced(TAIL)
    assert round((1 - 0.99 ** 100) * 100) == 63


@proof("5cb543b44c")
def why63(s):
    assert round(0.99 ** 100, 2) == 0.37 and round(1 - 0.99 ** 100, 2) == 0.63


@proof("8d6e33094e")
def tail_name(s):
    s.sourced(TAIL, "The Tail at Scale")
    s.shows("2013")


@proof("3b0290cc4e")
def twenty(s):
    assert round((1 - 0.99 ** 20) * 100) == 18
    s.says("independently")


@proof("0eba0ffe7f")
def hedging(s):
    s.sourced(TAIL)


@proof("6fafc808d0")
def budget(s):
    assert [row["value"] for row in s.p["data"]] == [60, 40, 80, 120] and 300 - 60 - 40 - 80 == 120


@proof("6749bd7ec4")
def pass_deadline(s):
    assert (300 - 60, 300 - 60 - 40, 300 - 60 - 40 - 80) == (240, 200, 120)
    s.shows("240", "200", "120")


@proof("412c076450")
def coffee(s):
    s.sourced(LITTLE)
    assert 2 * 5 == 10


@proof("6ec9e0408d")
def little(s): s.sourced(LITTLE)


@proof("0f9c68516c")
def calm(s):
    s.sourced(LITTLE)
    assert 200 * 0.05 == 10


@proof("82f4c06f19")
def slow_db(s):
    s.sourced(LITTLE)
    assert 200 * 2 == 400 and 400 - 100 == 300


@proof("ffb5a9c8f1")
def queue_grows(s):
    finish = 100 / 2
    assert finish == 50 and 200 - finish == 150
    assert [row["value"] for row in s.p["data"]] == [(200 - finish) * t for t in (0, 15, 30, 45, 60)]


@proof("667b4f4afe")
def retry(s):
    s.illustrative("invented client that gives up after three seconds while its first request is still queued")


@proof("101c78f299")
def storm(s):
    assert [item["value"] for item in s.p["items"]] == [1, 3]


@proof("27d119c825")
def chairs(s):
    s.sourced(LITTLE)
    assert 10 / 0.1 == 100


@proof("95ef9a2f50")
def chairs_slow(s):
    s.sourced(LITTLE)
    assert 10 / 1 == 10


@proof("11e1a531ea")
def per_second(s):
    assert 24 * 3600 == 86400 and round(10_000_000 / 86400) == 116


@proof("e733eb1f7f")
def peak(s):
    assert 340 < 116 * 3 < 360
    s.says("assumption")


@proof("efdb5af322")
def one_server(s):
    s.sourced(LITTLE)
    assert 20 / 0.1 == 200


@proof("520b71d64a")
def three(s):
    assert 1 < 350 / 200 < 2 and 2 * 200 >= 350
    s.says("spare")


@proof("db75864de3")
def hot(s): s.illustrative("qualitative queueing advice: waits grow as utilisation approaches full, no figure claimed")


@proof("ce89633962")
def storage_day(s):
    assert 10_000_000 * 2_000 == 20 * 10 ** 9
    s.says("assumption")


@proof("ffca22d6d1")
def storage_year(s):
    year_tb = 20 * 365 / 1000
    assert year_tb == 7.3 and [item["value"] for item in s.p["items"]] == [7.3, round(year_tb * 3, 1)]


@proof("ae2e0c242a")
def bytes_sent(s):
    assert 50_000 * 10_000_000 == 500 * 10 ** 9 and 500 * 30 == 15_000


@proof("c783ccfe8d")
def bill(s):
    s.sourced(PRICE, "$0.090 per GB", "$0.085", "100 GB")
    full = 10_240 * 0.09 + (15_000 - 100 - 10_240) * 0.085
    small = (15_000 / 5 - 100) * 0.09
    assert [row["value"] for row in s.p["data"]] == [int(full), round(small)]
    s.shows("Dec 2026")


@proof("4916f91f5e")
def logs(s):
    assert 10_000_000 * 5 == 50_000_000


@proof("64e145867b")
def your_turn(s):
    assert round((1 - 0.99 ** 30) * 100) == 26   # the answer, kept off screen


@proof("166767713d")
def three_lose(s):
    assert (3 - 1) * 200 >= 350
    s.says("two still carry")
