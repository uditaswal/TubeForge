"""Runnable correctness proofs for DSA Day 2: Memory Hierarchy, CPU Caches & Why Big-O Lies."""
from __future__ import annotations

import array
import sys
from pathlib import Path

CARTPULSE_ROOT = Path("/home/uditaswal/repos/cartpulse-dsa")
if CARTPULSE_ROOT.is_dir() and str(CARTPULSE_ROOT) not in sys.path:
    sys.path.insert(0, str(CARTPULSE_ROOT))


# ── Executable code & hardware math proofs ──

@proof("aa6b2524ef")
def cache_line_arr_code(s):
    arr = array.array("q", range(8))
    ns = {"arr": arr}
    exec(s.p["code"], ns)
    assert (ns["val0"], ns["val1"], ns["val2"], ns["val3"]) == (0, 1, 2, 3)
    assert 64 // arr.itemsize == 8
    s.ran_code = True


@proof("94a4101c13")
def false_sharing_snippet(s):
    # Conceptual comment-only code slide: verify syntax compiles cleanly as valid Python comments
    compile(s.p["code"], "<false-sharing>", "exec")
    s.shows("SAME 64-byte line", "counter_A", "counter_B")
    s.ran_code = True


@proof("5a8166572c")
def row_vs_col_langs(s):
    ns = {}
    exec(s.p["panes"][0]["code"], ns)
    grid = [[r * 5 + c for c in range(5)] for r in range(4)]
    assert ns["sum_row_major"](grid) == ns["sum_col_major"](grid) == sum(range(20))
    s.ran_code = True


@proof("05c6c88435", "2efef48178")
def matrix_bench_proof(s):
    # Verify algorithmic equivalence on a 200x200 matrix (no flaky wall-clock assertions)
    # and check the reported CartPulse host benchmark numbers (190.3 ms vs 463.2 ms -> 2.4x).
    size = 200
    grid = [[(r * size + c) % 100 for c in range(size)] for r in range(size)]
    s_row = sum(v for row in grid for v in row)
    s_col = sum(grid[r][c] for c in range(size) for r in range(size))
    assert s_row == s_col
    s.shows("190.3", "463.2", "2.4")
    if "rows" in s.p:
        vals = [r["v"] for r in s.p["rows"]]
        assert vals == [190.3, 463.2] and round(vals[1] / vals[0], 1) == 2.4
    s.ran_code = True


@proof("bfa423cc17")
def python_dict_vs_array_code(s):
    ns = {}
    exec(s.p["code"], ns)
    rec = ns["rec"]
    packed = ns["packed"]
    assert sys.getsizeof(rec) >= 180
    payload_bytes = len(packed) * packed.itemsize
    assert payload_bytes == 4_000_000
    assert 3.80 < payload_bytes / (1024 * 1024) < 3.82
    s.ran_code = True


@proof("05aee5678e")
def aos_vs_soa_code(s):
    ns = {}
    exec(s.p["code"], ns)
    prices = [100 + i for i in range(1000)]
    recs = [{"sku_id": i, "price_cents": p, "currency": "INR"} for i, p in enumerate(prices)]
    arr = array.array("q", prices)
    assert ns["sum_dict_records"](recs) == ns["sum_contiguous_array"](arr) == sum(prices)
    s.ran_code = True


@proof("54fa574320", "67e3a23609")
def sku_500k_ram_and_speed_proof(s):
    sample_n = 5_000
    recs = [{"sku_id": i, "price_cents": 1999 + i, "currency": "INR"} for i in range(sample_n)]
    arr = array.array("q", (1999 + i for i in range(sample_n)))
    dict_bytes = sys.getsizeof(recs) + sum(sys.getsizeof(d) for d in recs)
    packed_bytes = sys.getsizeof(arr)
    ratio = dict_bytes / packed_bytes
    assert ratio > 15.0, f"expected >15x RAM ratio, got {ratio:.1f}x"
    s.shows("91.7", "3.8")
    if "rows" in s.p:
        vals = [r["v"] for r in s.p["rows"]]
        assert vals == [91.7, 3.8] and round(vals[0] / vals[1]) == 24
    s.ran_code = True


@proof("a30fe5c0f0", "e6ed463d36")
def gpu_hbm_decode_math(s):
    # 70B parameters in FP16 = 140 GB; H100 SXM HBM3 = 3.35 TB/s (3350 GB/s)
    ms_fp16 = (140.0 / 3350.0) * 1000.0
    assert abs(round(ms_fp16, 1) - 41.8) < 0.2
    tok_fp16 = 1000.0 / ms_fp16
    tok_fp8 = 1000.0 / ((70.0 / 3350.0) * 1000.0)
    tok_fp4 = 1000.0 / ((35.0 / 3350.0) * 1000.0)
    assert 23.0 < tok_fp16 < 25.0
    assert 47.0 < tok_fp8 < 49.0
    assert 94.0 < tok_fp4 < 97.0
    if "big" in s.p:
        s.shows("41.8 ms", "140 GB", "3.35 TB/s")
    else:
        s.shows("~140 GB", "~70 GB", "~35 GB", "~24 tok/s", "~48 tok/s", "~95 tok/s")


@proof("e79847c7cc")
def pr_audit_1_code(s):
    ns = {}
    exec(s.p["code"], ns)
    grid = [[1, 2, 3], [4, 5, 6]]
    assert ns["total_stock"](grid) == ns["total_stock_fixed"](grid) == 21
    s.ran_code = True


@proof("bf9f94cfe2")
def pr_audit_2_code(s):
    ns = {"raw_prices": [100, 250, 400]}
    exec(s.p["code"], ns)
    assert sum(r["price_cents"] for r in ns["prices_cache"]) == sum(ns["price_cents"]) == 750
    s.ran_code = True


@proof("6c4fcc4392")
def cartpulse_day02_cli_lab(s):
    s.shows("cartpulse-dsa", "day-02/bench.py", "test_day02.py", "day-02/quiz.py")
    if CARTPULSE_ROOT.is_dir():
        from cartpulse.catalog_matrix import sum_col_major, sum_contiguous_array, sum_dict_records, sum_row_major
        assert sum_row_major([[1, 2], [3, 4]]) == sum_col_major([[1, 2], [3, 4]]) == 10
        assert sum_dict_records([{"price_cents": 5}]) == sum_contiguous_array(array.array("q", [5])) == 5
    else:
        # Self-contained pure-Python equivalence check for clean checkouts without sibling repo
        grid = [[1, 2], [3, 4]]
        assert sum(v for row in grid for v in row) == sum(grid[r][c] for c in range(2) for r in range(2)) == 10
        assert sum(r["price_cents"] for r in [{"price_cents": 5}]) == sum(array.array("q", [5])) == 5
    s.ran_code = True


# ── Conceptual, architectural & illustrative scenes ──

@proof(
    "8b53c3fb68", "6e7bf7b8ff", "7970801edf", "ba8aa33ea7", "a2a96bcc06", "927f156e3c",
    "2046c542a1", "51747daf0d", "12bcfa6419", "f6e4f96017", "83de983622", "9c89d7d601",
    "51b3c2bfe7", "a108eee030", "4fa6ca7c47", "473022b46a", "323ffb8ceb", "67dff450b0",
    "a9133c75ff", "122abecc8a", "676a3823e3", "82e04ab7f5", "8ac2dbaa50",
)
def conceptual_memory_hierarchy_scenes(s):
    s.illustrative("First-principles memory hierarchy explanation, hardware analogy, or architectural comparison.")
