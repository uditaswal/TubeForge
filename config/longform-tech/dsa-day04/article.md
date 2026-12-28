---
description: "Why list.pop(0) made a 200k-order worker 422x slower: O(1) array addressing, amortized O(1) dynamic resizing, slice copies, in-place compaction, and paged KV caches in vLLM."
---

A single innocent line — `orders.pop(0)` — made a CartPulse order-draining worker **422x slower** on 200,000 orders (`11,742.8 ms` versus `27.8 ms` with `collections.deque`).

Nothing looked quadratic at first glance: there was only a single `while orders:` loop. Yet arrays derive every speed superpower *and* every hidden trap from one physical rule — **equal-sized slots packed side by side in contiguous memory**.

This guide builds static arrays, dynamic arrays, amortized $O(1)$ resizing, front-of-list shifts, slice copies, in-place compaction, and the **paged KV-cache** memory blocks behind modern LLM serving from first principles.

## Prerequisites

- Familiarity with $O(1)$ vs $O(n)$ vs $O(n^2)$ growth (Day 1) and contiguous memory (Day 2).
- Comfort reading short Python functions.

## 1. Why Array Indexing Is Always $O(1)$

Because an array places equal-sized slots back to back starting at a base address, reading slot `i` does not scan or search anything — the CPU computes the target memory address with one multiplication and one addition:

$$
\text{address}(i) = \text{base} + i \times \text{slot\_size}
$$

```python
base = 1000
slot_size = 8
fifth = base + 5 * slot_size  # 1040 — same 1 arithmetic step whether i=0 or i=5,000,000
```

Reading `a[5000]` costs the exact same time as reading `a[0]`.

## 2. Dynamic Arrays and Amortized $O(1)$ Resizing

A fixed-size static array cannot grow once its slots fill up. A **dynamic array** (Python `list`, JavaScript `Array`, C++ `std::vector`, Rust `Vec`) hides a resizable contiguous buffer behind `append()`:

- While `size < capacity`, `append()` writes the next open slot in $O(1)$.
- When `size == capacity`, the array allocates a **proportionally larger** contiguous block, copies all existing elements over, and frees the old block.

```python
class DynamicArray:
    def __init__(self) -> None:
        self.slots: list = [None]
        self.size = 0
        self.copies = 0

    def append(self, value) -> None:
        if self.size == len(self.slots):
            bigger = [None] * (len(self.slots) * 2)
            for i in range(self.size):
                bigger[i] = self.slots[i]
                self.copies += 1
            self.slots = bigger
        self.slots[self.size] = value
        self.size += 1
```

Why *must* growth be proportional (such as doubling) rather than adding 1 slot at a time?

| Growth Policy for `n = 10,000` Appends | Total Elements Copied | Asymptotic Cost |
| --- | --- | --- |
| Grow by `+1` slot each time | **49,995,000** ($\frac{n(n-1)}{2}$) | $O(n^2)$ |
| Double capacity when full (`2x`) | **16,383** (strictly $< 2n = 20{,}000$) | **Amortized $O(1)$** |

The geometric series $1 + 2 + 4 + \dots + 2^{k-1} = 2^k - 1 < 2n$ guarantees that every append pays at most a small constant number of copies on average ("drop two coins into a jar on every append to prepay the next move").

CPython's real `list` (`Objects/listobject.c`) grows slightly more gently than `2x` (~1.125x plus a small constant) to save RAM while staying proportional; its early allocated slot capacities follow `[4, 8, 16, 24, 32, 40, 52, 64, 76]`. When you already know the final length, pre-sizing once avoids even those copies.

## 3. Front-of-List Traps: `pop(0)` and `shift()`

Because elements must stay contiguous with no gaps, removing element `0` forces the runtime to shift **every remaining element** left by one slot:

- Draining 100 items with `pop(0)` shifts $0 + 1 + \dots + 99 = 4{,}950$ items.
- Draining 200 items shifts $19{,}900$ items — doubling input quadruples work ($O(n^2)$).

```python
from collections import deque


def drain_bad(items: list) -> list:
    out = []
    while items:
        out.append(items.pop(0))  # O(n) shift every iteration -> O(n^2) total!
    return out


def drain_good(items: list) -> list:
    q = deque(items)
    out = []
    while q:
        out.append(q.popleft())   # O(1) at both ends -> O(n) total!
    return out
```

In one local run of `day-04/bench.py` on this machine:

| Workload | `list.pop(0)` | `deque.popleft()` | Slowdown |
| --- | --- | --- | --- |
| 20,000 orders | 88.8 ms | ~2.7 ms | ~33x |
| 200,000 orders | **11,742.8 ms** | **27.8 ms** | **422x slower** |

*(Your wall-clock timings will vary by hardware, but the quadratic blow-up ratio holds on every machine.)*

## 4. Slices Copy, and Two-Pointer Compaction Fixes In-Place Deletes

In Python, `items = items[100:]` does **not** move a pointer — it allocates a brand-new list and copies every remaining element. Slicing a 100,000-element list in 100-item chunks inside a loop copies roughly **50,000,000 elements** (~500 copies per item!). Advance an index pointer instead:

```python
# O(n) — index stride without repeatedly copying the tail
def batches(items: list, size: int) -> list[list]:
    return [items[i : i + size] for i in range(0, len(items), size)]
```

Similarly, removing cancelled orders from the middle of a list with repeated `del` / `remove()` shifts the tail each time. A **two-pointer compaction pass** overwrites kept slots in a single $O(n)$ sweep:

```python
def compact(items: list[str], cancelled: str = "x") -> list[str]:
    write = 0
    for item in items:
        if item != cancelled:
            items[write] = item
            write += 1
    del items[write:]
    return items

assert compact(["A", "x", "B", "x", "C", "x"]) == ["A", "B", "C"]
```

And whenever you filter `new_orders` against `seen_orders`, convert `seen_orders` to a `set` first — scanning a 10,000-item list inside a 10,000-item loop burns `100,000,000` comparisons.

::lab{id="dsa-day04-arrays-bench"}

## 5. Old Engineering to AI Era: Padding Waste and Paged KV Cache (vLLM)

Dynamic arrays appear directly inside GPU LLM serving. Suppose a batch holds four prompts of lengths `100`, `200`, `300`, and `1,000` tokens. Packing them into a single dense rectangular tensor requires `4 x 1,000 = 4,000` token slots even though only `1,600` tokens are real — **60% wasted padding**.

Worse, because you do not know ahead of time how many tokens a user's reply will generate, pre-reserving one giant contiguous KV-cache array per request fragments GPU VRAM and caps concurrency.

**PagedAttention (vLLM)** borrows the operating-system virtual-memory trick: split each request's KV cache into small fixed-size **blocks** (pages) scattered anywhere in GPU memory, indexed by a tiny block table. Looking up token `t` with block size `B` is pure integer division and modulo — back to $O(1)$ arithmetic with near-zero fragmentation:

```mermaid
flowchart LR
    T["Logical token index t = 36 (block size B = 16)"] --> D["block_idx = 36 // 16 = 2\noffset = 36 % 16 = 4"]
    D --> BT["Block Table: [0 -> Phys 7, 1 -> Phys 19, 2 -> Phys 4]"]
    BT --> P["Physical GPU Block 4, slot 4"]
```

```python
block_size = 16
token_index = 36
where = (token_index // block_size, token_index % block_size)  # (2, 4)
```

## Practice Quiz

::quiz{id="dsa-day04-arrays-quiz"}

## References & Companion Code

- CPython `list` growth policy (`Objects/listobject.c`): https://github.com/python/cpython/blob/main/Objects/listobject.c
- Python `collections.deque` documentation: https://docs.python.org/3/library/collections.html#collections.deque
- Kwon et al., *Efficient Memory Management for Large Language Model Serving with PagedAttention* (vLLM): https://arxiv.org/abs/2309.06180
- Companion GitHub folder (`day-04/` — `bench.py`, `CHEATSHEET.md`, `LEETCODE.md`, `pr-audit-1.md`, `pr-audit-2.md`, `quiz.py`, `test_day04.py`): https://github.com/uditaswal/cartpulse-dsa/tree/main/day-04
- Practice problems:
  - [Remove Element (LeetCode #27)](https://leetcode.com/problems/remove-element/)
  - [Remove Duplicates from Sorted Array (LeetCode #26)](https://leetcode.com/problems/remove-duplicates-from-sorted-array/)
  - [Rotate Array (LeetCode #189)](https://leetcode.com/problems/rotate-array/)
  - [Product of Array Except Self (LeetCode #238)](https://leetcode.com/problems/product-of-array-except-self/)
