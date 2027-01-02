"""Proofs for the six-ways video: every figure is checked against the raw results in evidence/."""
import json
import re
import subprocess
import tempfile
from pathlib import Path

E = Path("config/longform-tech/six-ways/evidence")
S = json.loads((E / "results_summary.json").read_text())


def rows(name):
    return [json.loads(line) for line in (E / name).read_text().splitlines()]


def squash(text):
    return re.sub(r"\s+", "", text)


@proof("e2fe8c8d22")
def hook(s):
    assert 500 < S["rattle"]["build_s"] < 570                      # "about nine minutes"
    assert 5.5 < S["rattle"]["cost_usd"] / S["rust"]["cost_usd"] < 7.0
    s.sourced("their servers made a second client wait about 5 s")


@proof("c667dc9530")
def output(s):
    real = (E / "sample.expected").read_text().splitlines()
    assert all(line in real for line, _meaning in s.p["rows"])


@proof("b28aa370b4")
def machine(s):
    s.sourced("g2-standard-8, 8 vCPU, 31 GB, Ubuntu 24.04.5", "Node 26.15.1, Bun 1.5.0, Python 3.15", "Rattle commit 3237c149")


@proof("8ea407e69a")
def method(s):
    s.sourced("200,000-line log", "five repetitions, median", "64 connections")


@proof("c00d114f75")
def phone_book(s): s.illustrative("a phone book as an everyday picture of binary search")


def execute(snippet, source):
    """Compile the on-screen function with the real reason table and call it for every u16 code."""
    table = re.search(r"(?:pub )?const REASONS.*?\n\];", source, re.S).group(0)
    entries = re.findall(r'\((\d{3}), "([^"]+)"\)', table)
    assert len(entries) == 15
    expected = " ".join(f'{code} => Some("{name}"),' for code, name in entries)
    run_for_all(table + "\n" + snippet +
                "\nfn main() { for code in 0..=u16::MAX { let want: Option<&str> = match code { " + expected +
                " _ => None }; assert_eq!(" + re.search(r"fn (\w+)", snippet).group(1) + "(code), want); } }\n")


def run_for_all(program):
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "main.rs").write_text("#![allow(unused)]\n" + program)
        subprocess.run(["rustc", "--edition", "2021", "-o", "main", "main.rs"], cwd=folder, check=True, timeout=120)
        subprocess.run([f"{folder}/main"], check=True, timeout=30)


@proof("b175741cea")
def rust_code(s):
    source = (E / "rust_reason.rs").read_text()
    assert squash(s.p["code"]) in squash(source)
    execute(s.p["code"], source)
    s.ran_code = True


@proof("9ab398c368")
def rust_numbers(s):
    assert S["rust"]["report_5m_peak_mb"] == 2.5 and 0.65 < S["rust"]["report_5m_s"] < 0.75


@proof("9319f4b212")
def node(s):
    n = S["node"]
    assert 1.8 < n["report_5m_s"] < 2.0 and 11500 < n["status_req_s"] < 11900 and 140 < n["server_rss_mb"] < 155


@proof("ccb6b18db3")
def bun_release(s):
    s.sourced("https://bun.com/blog/bun-v1.5", "released December 18, 2026", "71% to 91% less CPU", "10 to 14 seconds")


@proof("5684112189")
def bun_numbers(s):
    b, n = S["bun"], S["node"]
    assert round(b["report_5m_s"], 1) == 1.5 and round(b["report_5m_peak_mb"]) == 57
    assert b["report_5m_peak_mb"] < n["report_5m_peak_mb"] and round(b["server_rss_mb"]) == 57
    assert 23000 < b["status_req_s"] < 23500 and 1.9 < b["status_req_s"] / n["status_req_s"] < 2.1
    assert sorted(S, key=lambda k: -S[k]["status_req_s"])[:2] == ["blood", "bun"]


@proof("7c5dc2fefb")
def bun_memory(s):
    assert [e["value"] for e in s.p["entries"]] == [round(S[k]["server_rss_mb"]) for k in ("node", "bun", "python")]
    s.sourced("one peaked at 2538 MB")


@proof("2bb3ffecc9")
def python(s):
    p = S["python"]
    assert p["cost_usd"] < 0.44 and p["program_loc"] == 208 and round(p["report_5m_s"], 1) in (5.4, 5.5)
    assert round(p["report_5m_peak_mb"]) == 15
    assert min(S, key=lambda k: S[k]["cost_usd"]) == "python" and max(S, key=lambda k: S[k]["report_5m_s"]) == "python"


@proof("0ed5717e13")
def blood(s):
    b = S["blood"]
    assert round(b["report_5m_s"], 2) == 0.40 and b["report_5m_s"] == min(v["report_5m_s"] for v in S.values())
    assert round(b["cost_usd"], 2) == 2.24 and 3.5 < b["cost_usd"] / S["rust"]["cost_usd"] < 4.5


@proof("e7f826330c")
def setup(s):
    s.sourced("5:24:26 wall, peak 7652168 KB")
    assert round(7652168 * 1024 / 1e9, 1) in (7.7, 7.8)


@proof("4789552134")
def rattle_build(s):
    assert round(S["rattle"]["build_s"]) == s.p["rows"][0]["v"] and round(S["rattle"]["rebuild_s"], 1) == 15.8
    assert S["rust"]["rebuild_s"] < 5


@proof("60bdfd1bb5")
def gate(s): s.illustrative("a ticket gate as an everyday picture of requires and ensures")


@proof("3c7f1f513e")
def rattle_code(s):
    source = (E / "rattle_reason.rt").read_text()
    shown = s.p["code"]
    for part in ("#[total]", "requires ascending", "ensures hit", "ensures miss", "'halve: while low < high"):
        assert part in shown and part in source
    # The promises are checked by the Rattle build (it passed, and refused all three planted bugs).
    assert next(r for r in rows("results_verify.jsonl") if r["run"] == "rattle-1")["build"]["ok"]
    assert all(r["caught_by"] == "build" for r in rows("results_bugs.jsonl") if r["stack"] == "rattle")
    # Here the function body is executed, with the Rattle-only lines removed.
    plain = re.sub(r"#\[total\]\n|\n    (requires|ensures) .*(?=\n)", "", shown)
    table = re.search(r"const CODES.*?\n\];", source, re.S).group(0)
    run_for_all(table + "\n" + plain + "\nfn main() { for code in 0..=u16::MAX { "
                "assert_eq!(position(&CODES, code), CODES.iter().position(|&c| c == code)); } }\n")
    s.ran_code = True


@proof("f1c9c496c5")
def rattle_cost(s):
    r = S["rattle"]
    assert round(r["cost_usd"], 2) == 3.75 and round(r["output_tokens"], -3) == 60000 and 330 <= r["proof_loc"] <= 350
    assert 3.0 < r["output_tokens"] / S["rust"]["output_tokens"] < 3.6


@proof("a8697b8378")
def money(s):
    for name, dollars, tokens, minutes in s.p["rows"]:
        row = S[name.lower()]
        assert abs(float(dollars) - row["cost_usd"]) < 0.006 and int(tokens.replace(",", "")) == round(row["output_tokens"], -3)
        assert int(minutes) == round(row["session_s"] / 60)
    s.sourced("Total of 18 sessions: 24.92 USD")


@proof("9a850bc679")
def hidden(s):
    results = rows("results_verify.jsonl")
    assert len(results) == 18 and all(r["passed"] for r in results)


@proof("776b8f6f40")
def future(s):
    s.sourced("5:24:26", "research preview, not for production")


@proof("62abe0cbfc")
def price(s):
    # First run (unpinned) against the second; the article and research notes keep the first run's figures.
    s.sourced("Server req/s: Rust 35704, Rattle 36469, not pinned")
    assert 10300 < S["rust"]["status_req_s"] < 10700
