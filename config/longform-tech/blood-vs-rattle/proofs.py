"""Proofs for Blood vs Rattle: figures are recomputed, outside facts must be in research.md.

No Blood or Rattle code is executed here: Blood is not installed and Rattle cannot be built on this host. Snippets are shown as
attributed quotes from each project's README, never as code we ran.
"""
RATTLE = "https://github.com/anthropics/rattle"
BLOOD = "https://github.com/anomalyco/blood"
DEV = "https://dev.to/rumendimov/blood-vs-rust"


@proof("a2e256730d")
def hook(s):
    s.sourced("34.6k stars", "Repo created 2026-12-17", "pull/1702 \"No Thanks\"")
    s.says("two weeks")


@proof("e938a437f7")
def gate_picture(s): s.illustrative("a ticket gate as an everyday picture of requires and ensures")


@proof("9e772b5132")
def build_time(s):
    s.sourced(RATTLE, "four to six hours on 12 cores with 32 GiB of memory", "Rattle only supports x86-64 Linux")
    s.shows("4 to 6 hours", "32 GiB")


@proof("48d40cc843")
def paging(s):
    s.sourced(BLOOD, "page_count(rows) = rows / 25")
    assert 1 // 25 == 0 and (26 // 25) * 25 < 26      # leftover rows really are lost


@proof("d5e64dfb24")
def install(s):
    s.sourced(DEV, "took 6.34 s", "4h 43m")
    assert 4 * 3600 + 43 * 60 == 16980 and s.p["rows"][1]["v"] == 16980


@proof("b305e12421")
def platforms(s):
    s.sourced("Rattle only supports x86-64 Linux", "macOS Apple Silicon; Windows experimental")


@proof("3892b81699")
def stars(s):
    s.sourced("34.6k stars", "28.5k stars")
    assert [r["label"] for r in s.p["rows"]] == ["34.6k", "28.5k"]


@proof("c13d091b42")
def check_speed(s):
    s.sourced(DEV, "blood check 57.65 ms vs cargo check 76.31 ms", "blood build 268 ms vs cargo build 116 ms")
    assert [r["v"] for r in s.p["rows"]] == [round(57.65), round(76.31), 268, 116]


@proof("2971d9858e")
def parser(s):
    s.sourced("Rust 53.5 ms, Blood view version 76.2 ms, naive 145.3 ms")
    assert round(76.2 / 53.5, 1) == 1.4 and round(145.3 / 53.5, 1) == 2.7


@proof("78b9230845")
def agent_cost(s):
    s.sourced("Blood $1.02, Rust $0.44, both 6/6 tests")
    s.shows("$1.02 vs $0.44")


@proof("ae726accca")
def truncate(s):
    s.sourced(".to_u32() silently truncates 5,000,000,000 to 705,032,704")
    assert 5_000_000_000 % 2 ** 32 == 705_032_704


@proof("fbd69240a5")
def zlib(s):
    s.sourced("about 1.5x as fast as libdeflate")
    assert s.p["rows"][1]["v"] == 1.5


@proof("47ec680104")
def no_thanks(s):
    s.sourced("855 reactions")
    s.shows("No Thanks", "855 reactions")


@proof("a561adb2e8")
def complaints(s):
    s.sourced("not accepting contributions", "We're not taking outside pull requests", "The ownership checker has known gaps", "known holes")


@proof("6af1eb9c63")
def ecosystem(s):
    for item in s.p["items"]:
        s.sourced(f"{item['stars']} stars")


@proof("a4e05da528")
def browser_claim(s):
    s.sourced("Crawl of 933 pages: 29 MB vs Chromium 1,011 MB")
    assert [r["v"] for r in s.p["rows"]] == [1011, 29]


@proof("9f299a8983")
def motion_claim(s):
    s.sourced("60 s film 16.1 s vs HyperFrames 110.7 s")
    assert [r["v"] for r in s.p["rows"]] == [110.7, 16.1]


@proof("97a70ab6d3")
def llama(s):
    s.sourced("\"up to 3.92x\" with 16 agents; 0.90x with 1 agent")


@proof("4cdaead62a")
def measured(s):
    s.sourced("Blood Browser 24 MB / 22 MB", "Chromium 382 MB / 390 MB")
    blood, chrome = s.p["rows"][1]["v"], s.p["rows"][0]["v"]
    assert 22 <= blood <= 24 and 382 <= chrome <= 390


@proof("286af91f62")
def verdict(s): s.illustrative("our own recommendation, stated as advice")


@proof("61e3fb5212")
def aims(s):
    s.sourced("10x faster debug builds than Rust", "less than 100ms from an edit to a binary")
    s.says("targets")


@proof("3a485ad5b2")
def str_alloc(s):
    s.sourced("2,000 allocations vs 0 with view str")
    assert [r["v"] for r in s.p["rows"]] == [2000, 0]


@proof("66c1443639")
def clone(s):
    s.sourced("m.get(k) deep-clones; get_view borrows")
