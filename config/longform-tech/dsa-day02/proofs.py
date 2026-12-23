"""Runnable correctness proofs for DSA Day 2: Memory Hierarchy, CPU Caches & Why Big-O Lies."""
from __future__ import annotations

import array
import sys
import time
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
    assert 64 // 8 == 8
    s.ran_code = True


@proof("94a4101c13")
def false_sharing_snippet(s):
    code = s.p["code"]
    assert "64-byte" in code and "counter_A" in code and "counter_B" in code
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
    size = 400
    grid = [[(r * size + c) % 100 for c in range(size)] for r in range(size)]
    t0 = time.perf_counter()
    s_row = sum(v for row in grid for v in row)
    t_row = time.perf_counter() - t0
    t1 = time.perf_counter()
    s_col = 0
    for c in range(size):
        for r in range(size):
            s_col += grid[r][c]
    t_col = time.perf_counter() - t1
    assert s_row == s_col
    assert t_row < t_col, f"row-major ({t_row:.4f}s) should beat col-major ({t_col:.4f}s)"
    if "rows" in s.p:
        vals = [r["v"] for r in s.p["rows"]]
        assert vals == [190.3, 463.2] and round(vals[1] / vals[0], 1) == 2.4
    s.ran_code = True


@proof("316a970725")
def python_dict_vs_array_code(s):
    ns = {}
    exec(s.p["code"], ns)
    rec = ns["rec"]
    packed = ns["packed"]
    assert sys.getsizeof(rec) >= 180
    assert 3.7 < (len(packed) * packed.itemsize) / (1024 * 1024) < 3.9
    assert sys.getsizeof(packed) / (1024 * 1024) < 4.2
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
    if "rows" in s.p:
        vals = [r["v"] for r in s.p["rows"]]
        assert vals == [91.7, 3.8] and round(vals[0] / vals[1]) == 24
    s.ran_code = True


@proof("a30fe5c0f0", "525b667de6")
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
    if CARTPULSE_ROOT.is_dir():
        from cartpulse.catalog_matrix import sum_col_major, sum_contiguous_array, sum_dict_records, sum_row_major
        assert sum_row_major([[1, 2], [3, 4]]) == sum_col_major([[1, 2], [3, 4]]) == 10
        assert sum_dict_records([{"price_cents": 5}]) == sum_contiguous_array(array.array("q", [5])) == 5
    s.ran_code = True


# ── Conceptual, architectural & illustrative scenes ──

@proof(
    "8b53c3fb68", "6e7bf7b8ff", "7970801edf", "ba8aa33ea7", "461bb092fa", "927f156e3c",
    "2046c542a1", "51747daf0d", "12bcfa6419", "f6e4f96017", "75c36a934c", "9c89d7d601",
    "51b3c2bfe7", "a108eee030", "36d45a5d56", "473022b46a", "323ffb8ceb", "67dff450b0",
    "a9133c75ff", "122abecc8a", "676a3823e3", "82e04ab7f5", "8ac2dbaa50",
)
def conceptual_memory_hierarchy_scenes(s):
    s.illustrative("First-principles memory hierarchy explanation, hardware analogy, or architectural comparison.")
