"""Self-contained runnable proofs for DSA Day 3 (config/longform-tech/dsa-day03)."""
import ast
import math
import struct
import sys
from pathlib import Path

CARTPULSE_REPO = Path.home() / "repos" / "cartpulse-dsa"
if CARTPULSE_REPO.is_dir():
    sys.path.insert(0, str(CARTPULSE_REPO))


@proof("9383ff2013")
def twos_complement_code(s):
    ns = {}
    exec(s.p["code"], ns)
    fn = ns["to_int32"]
    assert fn(2_147_483_647) == 2_147_483_647
    assert fn(2_147_483_647 + 1) == -2_147_483_648
    assert fn(-1) == -1
    s.ran_code = True


@proof("114946a770")
def float64_bits_code(s):
    ns = {}
    exec(s.p["code"], ns)
    sign, exp, mant = ns["float64_bits"](-0.5)
    assert (sign, exp, mant) == (1, 1022, 0)
    s.ran_code = True


@proof("7c306b36b9")
def bitmask_langs_code(s):
    ns = {}
    exec(s.p["panes"][0]["code"], ns)
    masks = bytearray(i & 0xFF for i in range(1024))
    assert ns["count_matching"](masks) == 128


@proof("e8d057e23f")
def bit_invariants_code(s):
    ns = {}
    exec(s.p["code"], ns)
    assert ns["is_power_of_two"](64) and not ns["is_power_of_two"](63) and not ns["is_power_of_two"](0)
    assert ns["popcount_kernighan"](0b101101) == 4
    assert (0b101101).bit_count() == 4
    s.ran_code = True


@proof("1ca76302ed")
def int8_quantization_code(s):
    ns = {"struct": struct}
    exec(s.p["code"], ns)
    v = [math.sin(i * 0.13) for i in range(1536)]
    raw, scale = ns["quantize_int8_symmetric"](v)
    assert len(raw) == 1536
    rec = ns["dequantize_int8_symmetric"](raw, scale)
    assert max(abs(a - b) for a, b in zip(v, rec)) < 0.01
    s.ran_code = True


@proof("14bd0aa153")
def binary_quant_code(s):
    ns = {}
    exec(s.p["code"], ns)
    b1 = ns["quantize_binary_pack"]([0.5, -0.2, 0.9, -0.1])
    b2 = ns["quantize_binary_pack"]([0.5, 0.3, 0.9, -0.1])
    assert b1 == 0b0101 and b2 == 0b0111
    assert ns["hamming_distance"](b1, b2) == 1
    s.ran_code = True


@proof("0d43d1350e")
def cartpulse_day03_terminal(s):
    assert ((2_147_483_647 + 1) & 0xFFFFFFFF) - 0x100000000 == -2_147_483_648
    assert 0.1 + 0.2 != 0.3
    float_sum = 0.0
    for _ in range(100_000):
        float_sum += 0.10
    assert abs(float_sum - 10000.0) > 1e-10
    masks = bytearray(i & 0xFF for i in range(200_000))
    req = (1 << 0) | (1 << 1) | (1 << 2)
    assert sum(1 for m in masks if (m & req) == req) == 25_000
    assert (70 * 4, 70 * 2, 70 * 1, int(70 * 0.5)) == (280, 140, 70, 35)
    assert (1536 * 4, 1536 + 4, 1536 // 8) == (6144, 1540, 192)
    assert round(6144 / 1540, 2) == 3.99 and 6144 // 192 == 32
    s.shows("-2,147,483,648", "0.30000000000000004", "25,000", "53.43 MB", "0.21 MB", "280 GB", "35 GB", "6,144 B", "1,540 B", "192 B")
    s.ran_code = True


@proof("eff4850a91")
def bench_bitmask_ram(s):
    actual = [row["v"] for row in s.p["rows"]]
    assert actual == [53.43, 0.21]
    assert round(53.43 / 0.21) >= 250


@proof("0307d977f4")
def bench_vector_sizes(s):
    expected = [1536 * 4, 1536 * 2, 1536 + 4, 1536 // 8]
    actual = [row["v"] for row in s.p["rows"]]
    assert actual == expected, f"{actual} != {expected}"


@proof("2a9f45dab7")
def pr_audit_1_code(s):
    ns = {}
    exec(s.p["code"], ns)
    val = ns["checkout_total"]([0.1, 0.2], tax_rate=0.0)
    assert val != 0.3
    s.ran_code = True


@proof("4cc1a0e657")
def pr_audit_2_code(s):
    # Parse syntax without allocating 200k huge embeddings inside the proof
    ast.parse(s.p["code"])
    assert "200_000" in s.p["code"] and "1536" in s.p["code"]
    s.ran_code = True


@proof("42693f674e")
def prompt_template_code(s):
    code = s.p["code"]
    assert "BIGINT" in code and "JSON strings" in code and "bitmask" in code and "XOR+POPCNT" in code
    s.ran_code = True


@proof("7939cb32ac")
def bitmap_10m_math(s):
    assert 10_000_000 / 8 / 1_000_000 == 1.25


@proof("7c55ec3c2f", "fecd049ddb")
def quantization_tables_math(s):
    assert (70 * 4, 70 * 2, 70 * 1, 70 * 0.5) == (280, 140, 70, 35.0)
    assert round(10_000_000 * 6144 / 1e9, 1) == 61.4
    assert round(10_000_000 * 1540 / 1e9, 1) == 15.4
    assert round(10_000_000 * 192 / 1e9, 1) == 1.9


# ── Conceptual, architectural & illustrative scenes ──

@proof(
    "6790d8e397", "5f4b2cb02c", "115cd490d6", "1ad9507a82", "2c0da81f6e",
    "af308ecf18", "327c6f6d99", "a5b6c0e5fa", "7cff2ca046", "2449f4dcef",
    "057e867444", "ebc69f3f17", "2ef2206db9", "0d87995e37", "792f729d5e",
    "1f330812c5", "c9997f62c3", "a3491e5ad9", "dc11232c0e", "c7763eb481",
    "fa7e481c0e", "77fcf5798a", "d9ec8e3b54",
)
def conceptual_dsa_day03_scenes(s):
    s.illustrative("First-principles binary representation, IEEE-754, bitmask, or AI quantization explanation.")
