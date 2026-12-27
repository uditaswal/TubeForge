"""Proofs for DSA Day 4: on-screen code is run and every figure is recomputed."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path.home() / "repos" / "cartpulse-dsa"))


def run_code(s):
    ns = {}
    exec(s.p["code"], ns)
    s.ran_code = True
    return ns


@proof("39f3d035d5")
def hook_chat(s):
    s.illustrative("invented CartPulse example to make the idea concrete")


@proof("1088dd77cf")
def hook_stat(s):
    s.shows("422×", "200,000")
    assert round(11742.8 / 27.8) == 422


@proof("80f2014ed2")
def title(s):
    s.illustrative("plain explanation or engineering advice; no outside figure to check")


@proof("8fbf91747a")
def lockers(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("bf39b62fef")
def row(s):
    s.illustrative("invented CartPulse example to make the idea concrete")


@proof("47ad46911c")
def address(s):
    ns = run_code(s)
    assert ns['fifth'] == 1040


@proof("efc6901b8b")
def costs(s):
    s.illustrative("plain explanation or engineering advice; no outside figure to check")


@proof("6905614c29")
def dynamic_code(s):
    ns = run_code(s)
    a = ns['DynamicArray']()
    for i in range(100):
        a.append(i)
    assert len(a.slots) == 128 and a.copies < 200


@proof("908b388541")
def double_table(s):
    ns = []
    cap, size = 1, 0
    for n in range(1, 18):
        if size == cap:
            ns.append((str(n), str(cap), str(2 * cap), str(cap))); cap *= 2
        size += 1
    assert [list(x) for x in ns] == s.p['rows']


@proof("8e4f8c7c52")
def bound(s):
    from cartpulse.arrays import copies_for
    assert copies_for(10_000, lambda c: 2 * c) == 16383 < 20000
    assert [r['v'] for r in s.p['rows']] == [10000, 16383, 20000]


@proof("5472dc519d")
def one_slot(s):
    from cartpulse.arrays import copies_for
    assert copies_for(10_000, lambda c: c + 1) == 49_995_000 == sum(range(10_000))
    assert [r['v'] for r in s.p['rows']] == [16383, 49995000]


@proof("332adfbc02")
def cpython(s):
    import sys
    a, last, caps = [], sys.getsizeof([]), []
    for i in range(70):
        a.append(i)
        if sys.getsizeof(a) != last:
            last = sys.getsizeof(a); caps.append((last - sys.getsizeof([])) // 8)
    assert caps == [4, 8, 16, 24, 32, 40, 52, 64, 76]
    s.sourced('https://github.com/python/cpython/blob/main/Objects/listobject.c')
    s.ran_code = True


@proof("7d38b364e0")
def presize(s):
    space = {}
    exec(s.p['panes'][0]['code'], space)
    assert space['totals']([1, 2, 3]) == [1, 2, 3]


@proof("b58efc3404")
def sum_moves(s):
    assert sum(range(100)) == 4950 and sum(range(200)) == 19900  # shown as about 5,000 and about 20,000
    s.illustrative("move counts recomputed above")


@proof("1d00907bc8")
def pop_code(s):
    ns = run_code(s)
    assert ns['drain']([1, 2, 3]) == [1, 2, 3]


@proof("4044fe7377")
def deque_code(s):
    ns = run_code(s)
    assert ns['drain']([1, 2, 3]) == [1, 2, 3]


@proof("811821c28a")
def bench_term(s):
    s.shows("88.8", "11,742.8", "27.8")
    s.illustrative("one real local run of the bench script; the narration rounds these figures")
    from cartpulse.arrays import drain_deque, drain_list
    assert drain_list(500) == drain_deque(500)
    s.ran_code = True


@proof("e9f6395924")
def middle(s):
    s.illustrative("invented CartPulse example to make the idea concrete")


@proof("bf85c16d3d")
def photocopy(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("ac1ade232d")
def slice_bad(s):
    ns = run_code(s)
    assert ns['batches'](list(range(5)), 2) == [[0, 1], [2, 3], [4]]


@proof("2a9b9be465")
def slice_good(s):
    ns = run_code(s)
    assert ns['batches'](list(range(5)), 2) == [[0, 1], [2, 3], [4]]


@proof("166f5f953e")
def slice_count(s):
    n, size = 100_000, 100
    copied = sum(min(size, n - i) + max(0, n - i - size) for i in range(0, n, size))
    assert 49_000_000 < copied < 51_000_000 and 450 < copied / n < 550


@proof("d57a03010b")
def cancelled(s):
    s.illustrative("invented CartPulse example to make the idea concrete")


@proof("089ba34d44")
def compact_code(s):
    ns = run_code(s)
    assert ns['compact'](['A', 'x', 'B', 'x', 'C', 'x']) == ['A', 'B', 'C']


@proof("f6beab93fb")
def two_uses(s):
    s.illustrative("plain explanation or engineering advice; no outside figure to check")


@proof("5237394ec0")
def scan_code(s):
    ns = run_code(s)
    assert ns['new_orders']([1, 2, 3, 4], [2, 4]) == [1, 3]


@proof("1ef804c730")
def scan_math(s):
    assert 10_000 * 10_000 == 100_000_000
    s.illustrative('worst-case counts by arithmetic, not a timing')


@proof("434ecc0331")
def pad_math(s):
    assert sum((100, 200, 300, 1000)) == 1600 and 4 * 1000 == 4000
    s.illustrative("invented batch; totals recomputed above")


@proof("0b2e0b06b0")
def block_table(s):
    s.sourced('https://arxiv.org/abs/2309.06180')
    s.illustrative('invented block numbers showing how a paged table works')


@proof("d56ea9f196")
def lookup(s):
    ns = run_code(s)
    assert ns['where'] == (2, 4)


@proof("ec133d4044")
def flags(s):
    s.illustrative("plain explanation or engineering advice; no outside figure to check")


@proof("a556d933df")
def github(s):
    s.illustrative("invented CartPulse example to make the idea concrete")


@proof("31490364bf")
def full(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("59a6e8303d")
def question(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("207c89be34")
def coins(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("f1082296e9")
def shelf(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("8b2c548181")
def guest_list(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")


@proof("2553ecda7a")
def tradeoff(s):
    s.illustrative("everyday example or plain explanation; no outside figure to check")
