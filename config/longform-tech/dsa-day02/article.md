---
description: "Why two O(n) loops differ by 2.4x and dicts burn 24x more RAM: CPU L1/L2/L3 caches, 64-byte cache lines, row-vs-column traversal, AoS vs SoA, and GPU HBM decode bandwidth."
---

Two loops both have time complexity $O(n)$. Both visit the exact same 4,000,000 cells of a 2D inventory matrix and perform the exact same integer additions. Yet on real hardware in our CartPulse benchmark, one loop finishes in **190.3 ms** and the other takes **463.2 ms** (**2.4x slower**).

And in the same codebase, storing 500,000 product prices as Python dictionaries burns **91.7 MB** of RAM, while storing the exact same 500,000 numbers in a contiguous `array('q')` uses **3.8 MB** — **24x less memory** and over **3x faster** scans.

Big-O did not make a math error; Big-O assumes every memory access costs the same `1` unit. Real silicon has a **100x latency cliff** between L1 CPU cache and main RAM.

## Prerequisites

- Understanding of $O(n)$ loops and auxiliary space complexity (covered in Day 1).
- Familiarity with 2D lists/arrays and dictionaries in Python.

## 1. The Hardware Memory Latency Pyramid

A CPU does not fetch data directly from RAM on every instruction. It reads through a hierarchy of progressively smaller, faster caches:

| Memory Level | Typical Latency | Relative Cost | Physical Analogy |
| --- | --- | --- | --- |
| CPU Register | ~0.3 ns | 1x | Thought already in your head |
| L1 Cache (32–64 KB/core) | ~1 ns | ~3x | Sheet of paper in your hand |
| L2 Cache (256 KB–1 MB) | ~4 ns | ~13x | Notebook open on your desk |
| L3 Cache (16–64 MB shared) | ~15 ns | ~50x | Bookshelf across the room |
| Main RAM (DRAM) | ~100 ns | **~330x** | Walking to the library |
| NVMe SSD | ~50,000–100,000 ns | **~166,000x–330,000x** | Driving across town |

```mermaid
flowchart TB
    R["Registers (~0.3 ns)"] --> L1["L1 Cache (~1 ns)"]
    L1 --> L2["L2 Cache (~4 ns)"]
    L2 --> L3["L3 Cache (~15 ns)"]
    L3 --> RAM["Main RAM (~100 ns — 100x slower than L1)"]
    RAM --> SSD["NVMe SSD (~50-100 us)"]
```

*(Note: exact nanoseconds vary across CPU microarchitectures and NVMe generations; what stays universal is the multi-order-of-magnitude gap between L1 cache and main RAM.)*

## 2. 64-Byte Cache Lines and Spatial Locality

When your code reads a single 8-byte integer from RAM, the CPU **never** fetches only 8 bytes. It pulls an entire **64-byte cache line** into L1 cache — bringing **8 contiguous 64-bit integers** (`64 // 8 = 8`) in one trip:

```python
import array

arr = array.array("q", range(8))  # 8 contiguous 8-byte ints = one 64-byte cache line
val0, val1, val2, val3 = arr[0], arr[1], arr[2], arr[3]
# Reading arr[0] pulls arr[1..7] into L1 cache for free!
```

Two patterns unlock hardware speed:

- **Spatial locality:** Accessing adjacent addresses (`arr[0], arr[1], arr[2], ...`) earns 7 L1 hits per RAM fetch and lets the CPU's **hardware prefetcher** load the *next* cache line before your loop even asks for it.
- **Temporal locality:** Reusing recently touched values while they still sit in L1/L2 cache avoids going back to RAM.

Watch out for **false sharing** in multithreaded code: if Thread A increments `counter_A` and Thread B increments `counter_B` on the **same 64-byte cache line**, the CPU cores bounce cache-line ownership back and forth across cores even though the threads touch different variables.

## 3. Row-Major vs. Column-Major Matrix Scans

In Python, C, Rust, and JavaScript typed arrays, 2D grids are laid out in **row-major order**: elements of row 0 sit next to each other in memory, followed by row 1, and so on.

```python
def sum_row_major(grid: list[list[int]]) -> int:
    total = 0
    for row in grid:
        for val in row:
            total += val
    return total


def sum_col_major(grid: list[list[int]]) -> int:
    total = 0
    rows, cols = len(grid), len(grid[0])
    for c in range(cols):
        for r in range(rows):
            total += grid[r][c]
    return total
```

Both functions compute the exact same sum in $O(R \times C)$ time, yet in the CartPulse Day 2 benchmark over a 2,000 x 2,000 grid (`4,000,000` cells):

- **Row-major scan:** `190.3 ms` (sequential cache-line hits)
- **Column-major scan:** `463.2 ms` (**2.4x slower** — striding across rows evicts cache lines and defeats prefetching)

## 4. Pointer Chasing and AoS vs. SoA

Every Python `dict` is a heap-allocated hash table carrying hundreds of bytes of object overhead (`sys.getsizeof(rec) >= 180` bytes for a 3-key dict, plus separate heap objects for keys and values). Storing 500,000 SKUs as a `list[dict]` (**Array of Structs — AoS**) scatters pointers across RAM; scanning `price_cents` chases pointers from one cold memory address to another.

Switching to a columnar contiguous buffer (**Struct of Arrays — SoA**, such as `array('q')`, NumPy, Apache Arrow, or Parquet) packs raw 8-byte integers side by side:

```python
import array


def sum_dict_records(records: list[dict]) -> int:
    return sum(rec["price_cents"] for rec in records)


def sum_contiguous_array(prices: array.array) -> int:
    return sum(prices)
```

In the CartPulse 500,000-SKU benchmark (`day-02/bench.py`):

| Layout (500,000 SKUs) | Memory Footprint | Relative RAM | Access Pattern |
| --- | --- | --- | --- |
| `list[dict]` (AoS) | 91.7 MB | 24x | Pointer chasing across heap objects |
| `array('q')` (SoA) | **3.8 MB** (`4,000,000` raw bytes) | **1x** | Dense 64-byte cache-line streaming |

- **When AoS wins:** Transactional point lookups that read and mutate *every* field of one order at a time.
- **When SoA wins:** Analytical scans, batch pricing, vector math, and ML feature pipelines that sweep one or two numeric fields across hundreds of thousands of rows.

::lab{id="dsa-day02-memory-caches-bench"}

## 5. Old Engineering to AI Era: Why LLM Decode Is Memory-Bandwidth Bound

The exact same memory wall governs modern GPU inference. An NVIDIA H100 SXM GPU has enormous floating-point compute (Tensor Cores), connected via **3.35 TB/s (3,350 GB/s)** of **HBM3** memory bandwidth into tiny, ultra-fast on-chip **SRAM**.

Generating a single new token from a **70-billion-parameter model** in FP16 (`140 GB` of weights) must stream all `140 GB` of weights from HBM into the compute cores just to produce **one token**:

$$
\text{Minimum decode latency} = \frac{140\text{ GB}}{3{,}350\text{ GB/s}} \approx 41.8\text{ ms/token} \approx 24\text{ tok/s}
$$

Look what happens when you shrink weight bytes via quantization (keeping the exact same GPU):

| Precision (70B Model) | Weight Bytes Read / Token | HBM Bandwidth Ceiling (3.35 TB/s) |
| --- | --- | --- |
| FP16 (16-bit) | ~140 GB | ~24 tok/s (`~41.8 ms/tok`) |
| FP8 / INT8 (8-bit) | ~70 GB | ~48 tok/s (`~20.9 ms/tok`) |
| INT4 (4-bit) | ~35 GB | ~95 tok/s (`~10.4 ms/tok`) |

That is why **FlashAttention** tiles $Q, K, V$ blocks so intermediate attention scores stay inside fast on-chip SRAM instead of round-tripping the huge $L \times L$ matrix to HBM — and why `torch.Tensor.contiguous()` exists for the same reason as row-major matrix traversal.

## 6. Common Mistakes to Catch in Code Review

- **Column-major nested loops over row-major grids:** Check that the inner loop walks the contiguous last dimension (`grid[r][c]` with `c` innermost).
- **Caching half a million numeric metrics as `list[dict]`:** Switch hot numeric columns to `array`, NumPy, or Arrow buffers and measure both RAM (MB) and scan latency (ms).
- **Optimizing compute before checking memory traffic:** When a batch job or LLM endpoint is slow, check bytes moved per operation before micro-tuning arithmetic.

## Practice Quiz

::quiz{id="dsa-day02-memory-caches-quiz"}

## Companion Code & Practice

- Companion GitHub folder (`day-02/` — `bench.py`, `CHEATSHEET.md`, `LEETCODE.md`, `pr-audit-1.md`, `pr-audit-2.md`, `quiz.py`, `test_day02.py`): https://github.com/uditaswal/cartpulse-dsa/tree/main/day-02
- Practice problems:
  - [Product of Array Except Self (LeetCode #238)](https://leetcode.com/problems/product-of-array-except-self/)
  - [Rotate Image (LeetCode #48)](https://leetcode.com/problems/rotate-image/)
  - [Set Matrix Zeroes (LeetCode #73)](https://leetcode.com/problems/set-matrix-zeroes/)
  - [Move Zeroes (LeetCode #283)](https://leetcode.com/problems/move-zeroes/)
