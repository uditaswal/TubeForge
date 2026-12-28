---
description: "Two's complement 32-bit overflow, IEEE-754 float drift and JS 2^53 ID truncation, 1-byte bitmask packing (250x less RAM), hardware POPCNT, and INT8/INT4/1-bit AI quantization."
---

Why does `0.1 + 0.2 == 0.3` evaluate to `False` in both Python and JavaScript? Why does adding 1 cent to a `$21.47 million` total in a 32-bit SQL `INT4` column silently flip the balance negative? And how do classical bit operations shrink a 70-billion-parameter LLM by **8x** and a 1,536-dimensional embedding vector by **32x**?

Every number, flag, and neural-network weight in your stack is ultimately a fixed sequence of bits. Understanding how hardware interprets those bits prevents silent financial bugs, JSON ID corruption, and 200x memory bloat — and explains modern AI quantization from first principles.

## Prerequisites

- Comfort with basic binary numbers (base-2) and Python integers/bytes.
- Familiarity with memory footprint and cache lines (covered in Day 2).

## 1. Two's Complement and 32-Bit Signed Overflow

CPUs represent signed integers in **two's complement**: to negate a number $x$, flip every bit and add 1 (`-x == (~x) + 1`). That single convention lets hardware reuse the exact same adder circuit for positive and negative numbers with no duplicate `-0`.

A signed 32-bit integer (`int32`, SQL `INT4`) holds values in the range:

$$
[-2{,}147{,}483{,}648,\; +2{,}147{,}483{,}647]
$$

`INT32_MAX` is `0x7FFFFFFF` (a leading `0` sign bit followed by thirty-one `1`s). Add `1` in fixed-width 32-bit arithmetic and the carry flips the bit pattern to `0x80000000` — whose leading sign bit is `1`, wrapping straight to **`-2,147,483,648`**:

```python
def to_int32(value: int) -> int:
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked & 0x80000000 else masked

assert to_int32(2_147_483_647) == 2_147_483_647
assert to_int32(2_147_483_647 + 1) == -2_147_483_648
```

- **Production impact:** If a ledger stores cents in a 32-bit signed SQL column, crossing `$21,474,836.47` wraps negative. The exact same wrap causes the Year-2038 bug in 32-bit Unix second timestamps.
- **Rule:** Default to 64-bit signed integers (`BIGINT` / `int64`) for financial totals, counters, and Unix millisecond timestamps.

## 2. IEEE-754 Floating-Point, Money Drift, and the $2^{53}$ Snowflake Trap

Standard `float` in Python and `Number` in JavaScript use **IEEE-754 binary64**:

- **1 sign bit**
- **11 exponent bits** (bias `1023`)
- **52 explicit mantissa bits** (53 bits of effective significand precision)

```python
import struct


def float64_bits(x: float) -> tuple[int, int, int]:
    raw = struct.unpack(">Q", struct.pack(">d", x))[0]
    sign = (raw >> 63) & 1
    exponent = (raw >> 52) & 0x7FF
    mantissa = raw & ((1 << 52) - 1)
    return sign, exponent, mantissa

assert float64_bits(-0.5) == (1, 1022, 0)
```

Just as $1/3$ repeats endlessly in base-10 (`0.3333...`), $1/10$ (`0.1`) repeats endlessly in base-2 (`0.0001100110011...`). Rounding `0.1` and `0.2` to 52 mantissa bits produces `0.30000000000000004`. Summing `0.10` one hundred thousand times drifts away from `10000.0`.

Even more dangerous in web backends: because binary64 has **53 bits of significand**, gaps between consecutive representable floats widen as magnitudes grow. Above `Number.MAX_SAFE_INTEGER` ($2^{53} - 1 = 9{,}007{,}199{,}254{,}740{,}991$), adjacent representable numbers are **2 apart** — so raw 64-bit Snowflake order IDs sent as JSON numbers get silently rounded by JavaScript!

- **Rule 1:** Store money in integer smallest currency units (`amount_cents: int` / `BIGINT`), never floats.
- **Rule 2:** Serialize 64-bit IDs as JSON strings (`"order_id": "7318492019482716161"`).

## 3. Bitmasks, Bit-Packing, and Hardware POPCNT

Suppose every SKU in CartPulse carries 8 boolean feature flags (in stock, eligible for prime shipping, taxable, etc.). Storing 200,000 SKUs as Python `dict[str, bool]` objects consumes **53.43 MB** of RAM.

Pack all 8 booleans into **one single byte** inside a `bytearray` and 200,000 SKUs fit in **0.21 MB** — **over 250x less RAM** — while checking multiple flags simultaneously in one CPU bitwise `AND`:

```python
FLAG_IN_STOCK = 1 << 0
FLAG_PRIME = 1 << 1
FLAG_DISCOUNT = 1 << 2
REQUIRED = FLAG_IN_STOCK | FLAG_PRIME | FLAG_DISCOUNT


def count_matching(masks: bytearray) -> int:
    return sum(1 for m in masks if (m & REQUIRED) == REQUIRED)
```

For dense presence bitmaps, **10,000,000 users** require only `10,000,000 / 8 = 1.25 MB` of memory. Two classic bit invariants show up everywhere in systems code:

```python
def is_power_of_two(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


def popcount_kernighan(n: int) -> int:
    count = 0
    while n:
        n &= n - 1
        count += 1
    return count

assert (0b101101).bit_count() == popcount_kernighan(0b101101) == 4
```

Modern x86 and ARM CPUs execute `int.bit_count()` via a single hardware **`POPCNT`** instruction.

## 4. Old Engineering to AI Era: LLM & Vector Quantization

Quantization maps wide floating-point weights or embeddings into narrower integer or binary representations so models fit in GPU VRAM and stream faster across HBM bandwidth (Day 2):

```mermaid
flowchart LR
    FP32["FP32 (32-bit)\n70B = 280 GB\n1536-d = 6,144 B"] --> BF16["FP16 / BF16 (16-bit)\n70B = 140 GB\n1536-d = 3,072 B"]
    BF16 --> INT8["INT8 (8-bit)\n70B = 70 GB\n1536-d = 1,540 B"]
    INT8 --> INT4["INT4 (4-bit)\n70B = 35 GB (8x smaller)"]
    INT8 --> BIN["1-Bit Binary Vector\n1536-d = 192 B (32x smaller)\nXOR + POPCNT"]
```

| Format | Bits / Value | 70B LLM Weights | 1,536-d Vector | 10M Vectors RAM | Key Trade-off |
| --- | --- | --- | --- | --- | --- |
| **FP32** | 32 | 280 GB | 6,144 B | 61.4 GB | Training master weights; bulky for serving |
| **FP16 / BF16** | 16 | 140 GB | 3,072 B | 30.7 GB | BF16 preserves FP32 exponent range (avoids NaN overflow) |
| **INT8** | 8 | 70 GB | 1,540 B (1536 B + 4 B scale) | 15.4 GB | ~4x smaller, tiny symmetric quantization error |
| **INT4** | 4 | **35 GB** | 772 B | 7.7 GB | **8x smaller** — fits 70B weights on one high-VRAM GPU |
| **1-Bit Binary** | 1 | — | **192 B** | **1.9 GB** | **32x smaller** first-stage search via `XOR + POPCNT` |

Symmetric INT8 quantization compresses each float vector by scaling its maximum magnitude onto `[-127, 127]`, while 1-bit binary quantization stores only each dimension's sign bit and computes similarity in nanoseconds with XOR + hardware POPCNT:

```python
def quantize_int8_symmetric(vec: list[float]) -> tuple[bytes, float]:
    max_abs = max((abs(x) for x in vec), default=0.0)
    scale = (max_abs / 127.0) if max_abs > 0 else 1.0
    packed = bytes(((max(-127, min(127, round(x / scale)))) & 0xFF) for x in vec)
    return packed, scale


def quantize_binary_pack(vec: list[float]) -> int:
    bits = 0
    for i, x in enumerate(vec):
        if x >= 0.0:
            bits |= 1 << i
    return bits


def hamming_distance(a: int, b: int) -> int:
    return (a ^ b).bit_count()
```

In production retrieval pipelines, binary quantization is often used for fast first-stage candidate filtering (shrinking 10M vectors from `61.4 GB` to `1.9 GB`), followed by rescoring the top candidates in FP16 or INT8.

::lab{id="dsa-day03-bits-quantization-bench"}

## 5. Common Mistakes to Catch in Code Review

- **Using `float` for prices, taxes, or discounts:** Even `checkout_total([0.1, 0.2], tax_rate=0.0)` fails exact equality against `0.3`. Use integer cents (`int64`).
- **Returning 64-bit integer IDs unquoted in JSON:** Breaks JavaScript clients silently above $2^{53} - 1$.
- **Storing 200,000+ raw FP32 embeddings in Python lists or per-SKU boolean dicts:** Measure bytes per record and switch to typed contiguous arrays, bitmasks, or INT8/binary quantized buffers.

## Practice Quiz

::quiz{id="dsa-day03-bits-quantization-quiz"}

## Companion Code & Practice

- Companion GitHub folder (`day-03/` — `bench.py`, `CHEATSHEET.md`, `LEETCODE.md`, `pr-audit-1.md`, `pr-audit-2.md`, `quiz.py`, `test_day03.py`): https://github.com/uditaswal/cartpulse-dsa/tree/main/day-03
- Practice problems:
  - [Number of 1 Bits (LeetCode #191)](https://leetcode.com/problems/number-of-1-bits/)
  - [Hamming Distance (LeetCode #461)](https://leetcode.com/problems/hamming-distance/)
  - [Single Number (LeetCode #136)](https://leetcode.com/problems/single-number/)
  - [Sum of Two Integers (LeetCode #371)](https://leetcode.com/problems/sum-of-two-integers/)
  - [Reverse Bits (LeetCode #190)](https://leetcode.com/problems/reverse-bits/)
