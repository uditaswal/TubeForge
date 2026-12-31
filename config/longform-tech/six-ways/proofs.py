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


@proof("17e4ca8c8b")
def hook(s):
    assert 500 < S["rattle"]["build_s"] < 570                      # "about nine minutes"
    assert "2538 MB" in (E.parent / "research.md").read_text()     # "two and a half gigabytes"
    assert 10 < S["rattle"]["cost_usd"] / S["rust"]["cost_usd"] < 12


@proof("c667dc9530")
def output(s):
    real = (E / "sample.expected").read_text().splitlines()
    assert all(line in real for line, _meaning in s.p["rows"])


@proof("b28aa370b4")
def machine(s):
    s.sourced("g2-standard-8, 8 vCPU, 31 GB, Ubuntu 24.04.5", "Node 26.15.1, Bun 1.5.0, Python 3.15", "Rattle commit 3237c149")


@proof("a4e8071eb8")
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
    program = ("use std::cmp::Ordering;\n" + table + "\n" + snippet +
               "\nfn main() { for code in 0..=u16::MAX { let want: Option<&str> = match code { " + expected +
               " _ => None }; assert_eq!(FUNCTION(code), want); } }\n")
    program = program.replace("FUNCTION", re.search(r"fn (\w+)", snippet).group(1))
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "main.rs").write_text("#![allow(unused)]\n" + program)
        subprocess.run(["rustc", "--edition", "2021", "-o", "main", "main.rs"], cwd=folder, check=True, timeout=120)
        subprocess.run([f"{folder}/main"], check=True, timeout=30)


@proof("4e70de5476")
def rust_code(s):
    source = (E / "rust_reason.rs").read_text()
    assert squash(s.p["code"]) in squash(source)
    execute(s.p["code"], source)
    s.ran_code = True


@proof("9b450cbbab")
def rust_numbers(s):
    assert S["rust"]["report_5m_peak_mb"] == 2.7 and 0.6 < S["rust"]["report_5m_s"] < 0.7


@proof("a7dc401295")
def node(s):
    n = S["node"]
    assert round(n["report_5m_s"], 1) == 2.5 and 11500 < n["status_req_s"] < 12500 and 160 < n["server_rss_mb"] < 180


@proof("ccb6b18db3")
def bun_release(s):
    s.sourced("https://bun.com/blog/bun-v1.5", "released December 18, 2026", "71% to 91% less CPU", "10 to 14 seconds")


@proof("213d5d0148")
def bun_numbers(s):
    b = S["bun"]
    assert b["report_5m_s"] == 1.5 and round(b["report_5m_peak_mb"]) == 62
    assert b["report_5m_peak_mb"] < S["node"]["report_5m_peak_mb"] / 2
    assert round(b["status_req_s"], -3) == 19000 and round(b["server_rss_mb"] / 1000, 1) == 1.9


@proof("7c5dc2fefb")
def bun_memory(s):
    assert [e["value"] for e in s.p["entries"]] == [2538, 178, 137]
    s.sourced("peaked at 2538 MB, 53-54 MB after 60 s rest", "Node peak 178 MB", "at most 137 MB")


@proof("84b666c54f")
def python(s):
    p = S["python"]
    assert p["cost_usd"] == 0.43 and p["program_loc"] == 189 and round(p["report_5m_s"], 1) == 5.6
    assert round(p["report_5m_peak_mb"]) == 13
    assert min(S, key=lambda k: S[k]["cost_usd"]) == "python" and max(S, key=lambda k: S[k]["report_5m_s"]) == "python"


@proof("904df14925")
def blood(s):
    assert S["blood"]["report_5m_s"] == 0.38 == min(v["report_5m_s"] for v in S.values())
    assert S["blood"]["cost_usd"] == 2.174 and 3.5 < S["blood"]["cost_usd"] / S["rust"]["cost_usd"] < 4.5


@proof("e7f826330c")
def setup(s):
    s.sourced("5:24:26 wall, peak 7652168 KB")
    assert round(7652168 * 1024 / 1e9, 1) in (7.7, 7.8)


@proof("38e1547722")
def rattle_build(s):
    assert round(S["rattle"]["build_s"]) == s.p["rows"][0]["v"] and round(S["rattle"]["rebuild_s"], 1) == 15.7
    assert S["rust"]["rebuild_s"] < 5


@proof("60bdfd1bb5")
def gate(s): s.illustrative("a ticket gate as an everyday picture of requires and ensures")


@proof("6a055115d4")
def rattle_code(s):
    source = (E / "rattle_reason.rt").read_text()
    for part in ("ensures { specs.text_of result ≡ specs.phrase code }", "'search: while low < high", "#[total]"):
        assert squash(part) in squash(s.p["code"]) and squash(part) in squash(source)
    # The promise itself is checked by the Rattle build (it passed, and refused all three planted bugs).
    assert next(r for r in rows("results_verify.jsonl") if r["run"] == "rattle-1")["build"]["ok"]
    assert all(r["caught_by"] == "build" for r in rows("results_bugs.jsonl") if r["stack"] == "rattle")
    # Here the function body is executed, with the two Rattle-only lines removed.
    plain = re.sub(r"(#\[total\]\n|\n    ensures \{.*?\}(?=\n\{))", "", s.p["code"])
    execute(plain, source)
    s.ran_code = True


@proof("452615ba2f")
def rattle_cost(s):
    r = S["rattle"]
    assert round(r["cost_usd"]) == 6 and round(r["output_tokens"], -3) == 99000 and 650 < r["proof_loc"] < 700
    assert 5.5 < r["output_tokens"] / S["rust"]["output_tokens"] < 6


@proof("d0c9763e1b")
def money(s):
    for name, dollars, tokens, minutes in s.p["rows"]:
        row = S[name.lower()]
        assert abs(float(dollars) - row["cost_usd"]) < 0.006 and int(tokens.replace(",", "")) == round(row["output_tokens"], -3)
        assert int(minutes) == round(row["session_s"] / 60)
    s.sourced("Total of 18 sessions: 30.08 USD")


@proof("9a850bc679")
def hidden(s):
    results = rows("results_verify.jsonl")
    assert len(results) == 18 and all(r["passed"] for r in results)


@proof("776b8f6f40")
def future(s):
    s.sourced("5:24:26", "research preview, not for production")
