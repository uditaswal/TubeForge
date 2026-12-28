# Daily DSA Series Plan — Data Structures & Algorithms for the AI Era

> **New episode editorial target:** Plan 5–7 core concepts in 20–30 minutes. For each concept, move from (1) a relatable question, (2) a plain mental model, and (3) an everyday analogy or small example to (4) the name and visual mechanics, (5) a failure or trade-off, and optionally (6) compact code or a real number. The first three steps are required. This target supersedes older duration and coverage targets below for new episodes; existing episodes stay unchanged. The opt-in `teaching_quality` gate is being implemented and does not establish creative quality by itself.

> **Working Title:** *DSA for the AI Era: Think Like an Engineer, Let Agents Write the Code*
> **Audience:** Software engineers refreshing classic CS fundamentals ("old engineering → AI-era updates") and newer developers who use AI coding agents daily.
> **Format:** Daily long-form deep dives (**20–30 minutes** per episode), code-agnostic theory first, with **Pseudocode + Python + JavaScript** on-screen implementation snippets.
> **Cadence:** **34 Days · 34 Episodes · 8 Modules** (no fixed calendar dates; start on any Day 1).
> **Visual Theme & Thumbnail:** `"theme": "constellations"` (12 stars smoothly morphing Orion → Ursa Major → Cassiopeia → Cygnus → Lyra throughout each video) + `thumbnail.style = "series"` (observatory midnight + celestial gold).
> **Companion GitHub Repo:** **`cartpulse-dsa`** (*CartPulse* — e-commerce catalog & checkout engine; each day adds a runnable Python + JS implementation & real benchmark for that day's structure/algorithm).
> **Monetization / Originality Contract:** New episodes target **20–30 minutes** with 5–7 core concepts (never a 4-minute overview); teach every concept from first principles (never assume jargon like amortized `O(1)` or cache lines); use animated concept visualizers (`@curve`, `@array`, `@arch`, `@code`/`@langs`, `@bench`, `@term`, `@image` illustrations) keeping text cards ≤ 20% (`"teaching_quality": true`); BGM defaults to `-28 dB` below voice; prove every code/benchmark scene via `proofs.py`; write clean `DSA`/`AI`/`KV` in graphics (never `D-S-A`).

---

## 1. Editorial Philosophy (Why This Series Exists in the AI World)

1. **Theory, Complexity & Trade-offs — Not LeetCode Grinding:**
   - We do **not** spend 45 minutes walking through memorized LeetCode tricks. AI coding agents already generate boilerplate loops, inversions, and traversals in seconds.
   - Instead, every episode teaches **how the structure lives in memory, its exact Time & Space Complexity (best/average/worst/amortized), failure modes, and when to choose it over alternatives.**
2. **Code-Agnostic First, Tri-Language Snippets Second:**
   - Every concept is taught visually first (diagrams, memory layouts, state transitions, complexity curves).
   - On-screen code snippets appear strictly as **concrete implementation examples** in **Pseudocode, Python, and JavaScript** so viewers recognize the exact shape of the structure regardless of stack.
3. **"What to Tell Your Agent" & "Old Engg → AI Update" in Every Episode:**
   - **What to tell the agent:** Exact architectural constraints and complexity budgets to put in a prompt (e.g., *"use a bounded min-heap of size k so memory stays $O(k)$, not a full sort"*).
   - **PR audit checklist:** The top 2–3 silent performance bugs AI agents introduce for that structure (e.g., hidden $O(n)$ list shifts, accidental deep copies, unbounded recursion).
   - **Old Engg → AI Era Update:** How each classic CS concept directly powers modern AI infrastructure (LLMs, RAG, vector databases, KV caches, agent orchestration, tokenizers, and inference engines).

---

## 2. Standard Episode Blueprint (35–60 min)

| Segment | Time | What Happens on Screen |
| --- | --- | --- |
| **1. Hook & Real-World Failure** | 0:00–3:00 | A real production / AI-agent bug caused by picking the wrong structure or complexity class. |
| **2. Mental Model & Memory Layout** | 3:00–15:00 | Code-agnostic visual explanation: contiguous vs pointer-based, CPU cache lines, invariants. |
| **3. Time & Space Complexity Deep Dive** | 15:00–28:00 | Best / average / worst / amortized Big-O, space overhead, and trade-off comparison table. |
| **4. Tri-Language Implementation Examples** | 28:00–40:00 | Clean, minimal **Pseudocode → Python → JavaScript** snippets illustrating the core operations (not problem-solving drills). |
| **5. Old Engg → AI Era Update** | 40:00–52:00 | Where this exact concept lives inside LLMs, RAG pipelines, vector DBs, or agent runtimes. |
| **6. Prompting & Auditing Your AI Agent** | 52:00–58:00 | Exact specification to give an agent + 3 red flags to catch when reviewing AI-generated code. |

---

## 3. Complete 34-Day Curriculum (8 Modules, All Core & AI-Era DSA Topics)

### Summary by Module

| Module | Days | Topics Covered | Target Episode Length |
| --- | --- | --- | --- |
| **1. Complexity, Memory & Hardware Reality** | Days 1–3 | Big-O/Amortized, RAM/Cache Locality, Bitwise & Quantization | 40–55 min |
| **2. Linear Data Structures & Strings** | Days 4–8 | Arrays/Dynamic Arrays, Linked Lists, Stacks/Queues/Deques, Strings/Unicode/Tokenizers, Pattern Matching & Full-Text Search (KMP/Rabin-Karp/Aho-Corasick) | 35–50 min |
| **3. Hashing & Fast Lookup** | Days 9–11 | Hash Tables & Collisions, Sets/Maps/Inverted Indexes, Caching (LRU/LFU) | 40–55 min |
| **4. Sorting, Searching & Selection** | Days 12–14 | Binary Search & Search-Space Reduction, Comparison vs Linear Sorts, Two Pointers & Sliding Windows | 35–50 min |
| **5. Trees, Heaps, Ranges & Prefix Structures** | Days 15–20 | Recursion & Call Stack, Binary Trees & BSTs, Balanced Trees (AVL/Red-Black/B+ Trees), Heaps & Priority Queues, Tries & Radix Trees, Range Queries (Segment Trees, Fenwick/BIT & Interval Trees) | 45–60 min |
| **6. Graphs & Network Algorithms** | Days 21–24 | Graph Representations & Traversals (BFS/DFS), Shortest Paths (Dijkstra/A*/Bellman-Ford), DAGs & Topological Sort, MST & Union-Find (DSU) | 45–60 min |
| **7. Algorithmic Paradigms** | Days 25–29 | Greedy Algorithms, Divide & Conquer, Backtracking & Pruning, Dynamic Programming I (1D & Memoization), Dynamic Programming II (2D, Edit Distance, Knapsack & State Compression) | 45–60 min |
| **8. Modern AI-Era, Concurrent & At-Scale DSA** | Days 30–34 | Concurrent & Persistent Data Structures (MVCC/Lock-Free/COW), Probabilistic & Streaming Structures, Spatial & Vector Indexes (KD-Tree/HNSW/IVF), External Memory & LSM-Trees, Capstone: Designing & Auditing Agent-Written Systems | 45–60 min |

---

### Module 1 — Complexity, Memory & Hardware Reality (Days 1–3)

- **Day 1 — Time & Space Complexity Beyond Textbook Big-O** *(45–55 min)*
  - *Core theory:* $O, \Omega, \Theta$, worst vs average vs amortized complexity, input-size cliffs ($n = 10^3$ vs $10^6$), hidden space complexity (auxiliary vs input).
  - *Code examples (Pseudo / Py / JS):* Nested-loop trap vs hash-assisted lookup; recursive stack space vs iterative $O(1)$ space.
  - *AI & Old-Engg update:* Why quadratic Transformer self-attention ($O(L^2)$ in context length) drove FlashAttention, sliding-window attention, and linear-attention research.
- **Day 2 — Memory Hierarchy, CPU Caches & Why Big-O Lies in Practice** *(40–50 min)*
  - *Core theory:* Registers, L1/L2/L3 cache lines, pointer chasing, contiguous vs fragmented allocation, locality of reference.
  - *Code examples:* Row-major vs column-major matrix traversal in Pseudocode, Python (lists vs NumPy/typed arrays), and JS (`Array` vs `Float32Array`).
  - *AI & Old-Engg update:* Why GPU HBM bandwidth—not FLOPs—bottlenecks LLM inference, and why contiguous tensors beat object graphs.
- **Day 3 — Bits, Numeric Representation & Compression Foundations** *(40–50 min)*
  - *Core theory:* Two's complement, IEEE-754 floats (FP32/FP16/BF16/INT8/INT4), bitmasks, bitwise sets, memory footprint math.
  - *Code examples:* Bitmask flags and compact bit-packing in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Model quantization (FP16 → INT4), binary/scalar embedding quantization in vector search, and why old-school bit-packing is suddenly critical again.

---

### Module 2 — Linear Data Structures & Strings (Days 4–8)

- **Day 4 — Static Arrays, Dynamic Arrays & Amortized Resizing** *(35–45 min)*
  - *Core theory:* Contiguous indexing $O(1)$, growth factors ($1.5\times$ vs $2\times$), amortized $O(1)$ append vs $O(n)$ mid-insert/delete, slice/copy traps.
  - *Code examples:* Dynamic array resize mechanics (`list` in Py, `Array` in JS) + hidden $O(n)$ `shift()`/`pop(0)` trap.
  - *AI & Old-Engg update:* Token ID buffers, batch padding, and paged memory blocks (vLLM PagedAttention) to stop KV-cache fragmentation.
- **Day 5 — Linked Lists (Singly, Doubly, Circular) & Pointer Costs** *(35–45 min)*
  - *Core theory:* $O(1)$ splice/delete with node handle vs $O(n)$ random access, pointer memory overhead, cache-miss penalty.
  - *Code examples:* Node wiring and doubly-linked splice in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Why modern engines rarely use linked lists for iteration, yet still rely on doubly-linked lists inside LRU caches and memory-pool free lists.
- **Day 6 — Stacks, Queues, Deques & Ring Buffers** *(35–45 min)*
  - *Core theory:* LIFO vs FIFO vs double-ended, circular/ring buffers for $O(1)$ zero-allocation streaming, monotonic stacks/queues (concept only).
  - *Code examples:* Ring buffer / `collections.deque` (Py) / circular array queue (JS) vs naive array `.shift()`.
  - *AI & Old-Engg update:* LLM token streaming buffers, continuous batching request queues, agent undo/checkpoint stacks, and backpressure.
- **Day 7 — Strings, Unicode, Immutability & Tokenization** *(40–50 min)*
  - *Core theory:* Immutable string concatenation ($O(n^2)$ trap), UTF-8 vs UTF-16 code units, grapheme clusters, memory overhead of string slices.
  - *Code examples:* String builder / join pattern and byte-vs-character indexing in Pseudo / Py / JS.
  - *AI & Old-Engg update:* How BPE/SentencePiece tokenizers work, why character count $\neq$ byte count $\neq$ token count, and prompt-chunking boundaries in RAG.
- **Day 8 — String Pattern Matching & Multi-Pattern Search (KMP, Rabin-Karp, Aho-Corasick)** *(40–50 min)*
  - *Core theory:* Why naive substring search hits $O(nm)$, rolling hashes (Rabin-Karp), prefix-function fallback (KMP $O(n+m)$), and multi-pattern automata (Aho-Corasick).
  - *Code examples:* Rolling-hash match and multi-keyword scanner in Pseudo / Py / JS (`CartPulse` catalog search & PII redaction).
  - *AI & Old-Engg update:* Real-time PII/secret scanning, prompt-injection keyword filters, and plagiarism/deduplication fingerprinting in LLM pipelines.

---

### Module 3 — Hashing & Fast Lookup (Days 9–11)

- **Day 9 — Hash Functions, Hash Tables & Collision Resolution** *(45–55 min)*
  - *Core theory:* Hash distribution, load factor, chaining vs open addressing (linear probing, Robin Hood), rehashing spikes, hash-DoS worst case $O(n)$.
  - *Code examples:* Minimal hash table bucket + probing illustration in Pseudo / Py (`dict`) / JS (`Map` vs plain object).
  - *AI & Old-Engg update:* Exact prompt/TTS response caching, deduplicating training corpora, and Locality-Sensitive Hashing (LSH) for near-duplicate detection.
- **Day 10 — Sets, Frequency Maps & Canonical Key Design** *(35–45 min)*
  - *Core theory:* Membership testing $O(1)$, set algebra (union/intersection/difference), composite & immutable keys, equality vs hash contracts.
  - *Code examples:* Deduplication and composite-key indexing in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Inverted indexes for BM25 keyword search in Hybrid RAG (combining sparse lexical lookup with dense embeddings).
- **Day 11 — Caching Structures: LRU, LFU & Eviction Policies** *(45–55 min)*
  - *Core theory:* Combining Hash Map + Doubly Linked List for $O(1)$ LRU, LFU frequency buckets, TTL expiration, cache stampede, hit-rate vs memory curves.
  - *Code examples:* Clean $O(1)$ LRU cache structure in Pseudo / Py (`OrderedDict` / custom) / JS (`Map` insertion-order trick).
  - *AI & Old-Engg update:* Semantic caching for LLM queries, prefix/KV-cache eviction in inference servers, and embedding cache layers.

---

### Module 4 — Sorting, Searching & Selection (Days 12–14)

- **Day 12 — Binary Search & Monotonic Search-Space Reduction** *(35–45 min)*
  - *Core theory:* $O(\log n)$ halving invariant, lower/upper bounds, searching over *answer spaces* (not just arrays), integer-overflow & off-by-one invariants.
  - *Code examples:* Standard & predicate-based binary search template in Pseudo / Py (`bisect`) / JS.
  - *AI & Old-Engg update:* Binary search for optimal batch size / GPU memory fit, latency SLA threshold tuning, and token-budget truncation.
- **Day 13 — Sorting Algorithms: Comparison Bounds vs Linear-Time Sorts** *(45–55 min)*
  - *Core theory:* Why comparison sorts cannot beat $\Omega(n \log n)$, Merge Sort vs Quick Sort vs Timsort (stability, in-place, worst-case pivots), Counting/Radix Sort $O(n + k)$.
  - *Code examples:* Merge vs partition concept + language built-in comparator stability in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Reranking retrieved RAG documents, top-$p$ (nucleus) sampling sorting logits, and why stability matters when combining multi-signal rankings.
- **Day 14 — Two Pointers, Sliding Windows & Prefix Sums** *(35–45 min)*
  - *Core theory:* Turning $O(n^2)$ nested scans into $O(n)$ single-pass sweeps, fixed vs variable windows, prefix-sum $O(1)$ range queries.
  - *Code examples:* Sliding window & prefix sum patterns in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Sliding-window rate limiters for LLM APIs, overlapping document chunking in RAG, and cumulative probability distributions (CDF) for token sampling.

---

### Module 5 — Trees, Heaps, Ranges & Prefix Structures (Days 15–20)

- **Day 15 — Recursion, Call Stacks & Tree Traversal Models** *(40–50 min)*
  - *Core theory:* Stack frames, recursion depth limits, tail recursion, converting recursion to explicit stacks, Pre/In/Post-order & Level-order semantics.
  - *Code examples:* Recursive vs iterative DFS/BFS tree walk in Pseudo / Py / JS.
  - *AI & Old-Engg update:* AST walking for AI code-indexing tools, recursive JSON/HTML chunkers, and preventing stack overflow in agent-generated parsers.
- **Day 16 — Binary Trees & Binary Search Trees (BST)** *(40–50 min)*
  - *Core theory:* Ordered hierarchy, $O(h)$ search/insert/delete, why unbalanced BSTs degrade to $O(n)$ linked lists on sorted input.
  - *Code examples:* BST lookup/insert invariant in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Decision trees and Gradient Boosted Trees (XGBoost/LightGBM)—still unbeaten on tabular data—and why tree depth controls latency & overfitting.
- **Day 17 — Self-Balancing Trees: AVL, Red-Black & B/B+ Trees** *(50–60 min)*
  - *Core theory:* Height invariants ($O(\log n)$ guaranteed), rotations conceptually, why RAM uses Red-Black trees while **disks & databases use wide B+ Trees** (page alignment).
  - *Code examples:* Conceptual rotation & B-Tree node fan-out simulation in Pseudo / Py / JS.
  - *AI & Old-Engg update:* How Postgres (`pgvector` metadata indexes) and SQLite B-Trees actually execute your app's queries alongside vector lookups.
- **Day 18 — Heaps, Priority Queues & Top-$K$ Selection** *(45–55 min)*
  - *Core theory:* Complete binary tree stored in a flat array, heapify $O(n)$ vs push/pop $O(\log n)$, streaming Top-$K$ in $O(n \log k)$ time & $O(k)$ space.
  - *Code examples:* Array-backed binary heap + bounded Top-$K$ in Pseudo / Py (`heapq`) / JS (minimal binary heap).
  - *AI & Old-Engg update:* **Top-$K$ token sampling**, **Beam Search** decoding, priority job scheduling for multi-agent queues, and vector-search candidate queues.
- **Day 19 — Tries, Radix Trees & Prefix Matching** *(40–50 min)*
  - *Core theory:* $O(L)$ lookup independent of dictionary size $N$, memory explosion of naive tries vs compressed Radix/Patricia trees.
  - *Code examples:* Trie node insert/prefix-check in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **RadixAttention (SGLang)** prefix-tree KV-cache reuse across shared system prompts, tokenizer vocabularies, and autocomplete/router matching.
- **Day 20 — Range Queries & Intervals: Fenwick (BIT), Segment Trees & Interval Trees** *(45–55 min)*
  - *Core theory:* Why prefix sums break under updates ($O(n)$ rebuild), Fenwick/BIT & Segment Trees for $O(\log n)$ point updates + range sums/mins, Interval Trees for overlapping time windows.
  - *Code examples:* Compact Fenwick Tree + interval overlap query in Pseudo / Py / JS (`CartPulse` live sales-window analytics & promo-schedule conflict checks).
  - *AI & Old-Engg update:* Real-time token-spend / latency window rollups, time-series anomaly detection, and temporal chunk overlap queries in RAG.

---

### Module 6 — Graphs & Network Algorithms (Days 21–24)

- **Day 21 — Graph Representations & Traversals (BFS / DFS)** *(45–55 min)*
  - *Core theory:* Adjacency list $O(V + E)$ vs adjacency matrix $O(V^2)$, directed/undirected, weighted/unweighted, cycle detection, connected components.
  - *Code examples:* Adjacency list + BFS/DFS with `visited` set in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Knowledge Graphs & **GraphRAG**, codebase dependency graphs, and preventing infinite loops in multi-agent state graphs.
- **Day 22 — Shortest Paths: BFS, Dijkstra, Bellman-Ford & A\*** *(50–60 min)*
  - *Core theory:* Unweighted (BFS) vs non-negative weights (Dijkstra $O((V+E)\log V)$) vs negative weights (Bellman-Ford $O(VE)$) vs heuristic-guided search (**A\***).
  - *Code examples:* Dijkstra with priority queue + A\* heuristic hook in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Tree-of-Thoughts / Monte Carlo Tree Search (MCTS) reasoning, cost/latency-aware LLM model routing, and agent planning search.
- **Day 23 — DAGs, Topological Sort & Dependency Scheduling** *(40–50 min)*
  - *Core theory:* Directed Acyclic Graphs, in-degree Kahn's algorithm $O(V + E)$ vs DFS post-order, cycle rejection, critical path length.
  - *Code examples:* Kahn's topological sort in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **Autograd computation graphs** (PyTorch/JAX), LLM workflow/agent orchestrators (LangGraph, Airflow, build pipelines), and parallel tool execution.
- **Day 24 — Minimum Spanning Trees & Disjoint Set Union (Union-Find)** *(45–55 min)*
  - *Core theory:* Union-Find with path compression + union by rank ($O(\alpha(n)) \approx O(1)$), Kruskal's & Prim's MST concepts.
  - *Code examples:* Compact Union-Find class in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Entity resolution & clustering duplicate records/documents before RAG ingestion, hierarchical clustering, and network topology optimization.

---

### Module 7 — Algorithmic Paradigms (Days 25–29)

- **Day 25 — Greedy Algorithms & When Local Choices Fail** *(40–50 min)*
  - *Core theory:* Greedy-choice property, optimal substructure, interval scheduling, Huffman coding, and classic counterexamples where greedy fails.
  - *Code examples:* Interval scheduling & greedy selection in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **Greedy decoding** ($T = 0$) vs Beam Search/sampling in LLMs, BPE tokenizer merges, and greedy context-window packing.
- **Day 26 — Divide & Conquer and Master Theorem Intuition** *(40–50 min)*
  - *Core theory:* Split → solve independently → combine; recurrence intuition ($T(n) = aT(n/b) + f(n)$); parallelism advantages.
  - *Code examples:* Divide-and-conquer reduction pattern in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Map-Reduce summarization over huge documents, tensor/pipeline parallelism across GPUs, and Strassen/tiled matrix multiplication.
- **Day 27 — Backtracking, State-Space Search & Pruning** *(45–55 min)*
  - *Core theory:* Exponential $O(b^d)$ search trees, constraint propagation, branch-and-bound pruning, why early pruning beats faster CPUs.
  - *Code examples:* Clean choose → explore → unchoose template with pruning guard in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Constrained/structured JSON decoding (grammar-guided token masking), agentic plan-and-backtrack recovery, and test-case synthesis.
- **Day 28 — Dynamic Programming I: 1D States, Memoization & Tabulation** *(45–55 min)*
  - *Core theory:* Identifying overlapping subproblems & state transitions, Top-Down (memoization) vs Bottom-Up (tabulation), avoiding exponential recomputation.
  - *Code examples:* 1D cost-minimization & coin/pricing DP in Pseudo / Py / JS (`CartPulse` bundle pricing & shipping tier optimizer).
  - *AI & Old-Engg update:* **KV-Cache IS Dynamic Programming** (memoizing past key/value projections so generation drops from $O(L^3)$ to $O(L^2)$).
- **Day 29 — Dynamic Programming II: 2D Tables, Edit Distance, Knapsack & Space Compression** *(50–60 min)*
  - *Core theory:* 2D DP tables (LCS, Levenshtein edit distance, 0/1 Knapsack), rolling-row space optimization ($O(nm) \to O(\min(n,m))$), and reconstructing the chosen path.
  - *Code examples:* Space-optimized edit distance & budget-bounded knapsack in Pseudo / Py / JS (`CartPulse` typo-tolerant search & cart promo packing).
  - *AI & Old-Engg update:* Viterbi/CTC speech alignment, git/code-diff algorithms for AI coding agents, and optimal context-window token packing.

---

### Module 8 — Modern AI-Era, Concurrent & At-Scale DSA (Days 30–34)

- **Day 30 — Concurrent, Lock-Free & Persistent Data Structures** *(45–55 min)*
  - *Core theory:* Why plain hash maps/queues corrupt under concurrency, striped locks vs lock-free CAS/ring buffers, structural sharing & Copy-on-Write / persistent trees (immutable snapshots).
  - *Code examples:* Thread-safe bounded queue & copy-on-write snapshot pattern in Pseudo / Py / JS (`CartPulse` concurrent inventory & undo history).
  - *AI & Old-Engg update:* Database MVCC snapshots, Git object DAGs, React/immutable agent state checkpoints, and multi-worker LLM batch queues.
- **Day 31 — Probabilistic & Streaming Data Structures** *(45–55 min)*
  - *Core theory:* Trading exactness for tiny memory: **Bloom Filters** (membership), **HyperLogLog** (cardinality), **Count-Min Sketch** (frequency), **Reservoir Sampling**.
  - *Code examples:* Compact Bloom Filter & Reservoir Sampling in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Web-scale training-data deduplication (MinHash), streaming telemetry/token analytics, and sampling massive evaluation datasets in $O(k)$ RAM.
- **Day 32 — Spatial & Vector Search Indexes (KD-Tree, IVF, PQ, HNSW)** *(50–60 min)*
  - *Core theory:* Curse of dimensionality (why KD-Trees fail at 1,536 dimensions), Exact $O(ND)$ brute force vs Approximate Nearest Neighbor (ANN): **IVF** (clustering), **Product Quantization (PQ)**, and **HNSW** (layered navigable small-world graphs), recall vs latency trade-offs.
  - *Code examples:* Cosine similarity brute-force vs conceptual IVF/HNSW graph hop in Pseudo / Py / JS.
  - *AI & Old-Engg update:* The exact engine inside Pinecone, Qdrant, Milvus, FAISS, and `pgvector` powering every production RAG system.
- **Day 33 — External Memory, LSM-Trees, Write-Ahead Logs & Append-Only Design** *(45–55 min)*
  - *Core theory:* When data doesn't fit in RAM: sequential I/O vs random I/O, **LSM-Trees** (MemTable + SSTables + compaction + Bloom filters), Write-Ahead Logs (WAL).
  - *Code examples:* Mini append-only log + in-memory index + compaction loop in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Why RocksDB, Kafka, SQLite WAL, and vector-DB write paths use LSM/append-only designs for high-throughput event and embedding ingestion.
- **Day 34 — Capstone: How to Spec, Prompt & Audit AI Agents Using DSA** *(50–60 min)*
  - *Core theory:* The Master Decision Matrix (Problem shape → Data Structure → Complexity Budget → Failure Mode).
  - *Walkthrough:* Taking 3 real AI-agent-generated PRs (a slow RAG deduplicator, an unbounded agent queue, an $O(n^2)$ transcript aligner), diagnosing complexity bottlenecks, and writing the exact DSA-grounded prompt that fixes them.
  - *Takeaway:* A reusable 1-page **DSA Spec & PR Review Cheat Sheet** for engineers working with AI coding agents.

---

## 4. Per-Episode Student Companion Kit (`cartpulse-dsa` on GitHub — Mandatory Every Day)

Every episode automatically ships **all 6 deliverables** (no reminders needed; single Python-only repo at `https://github.com/uditaswal/cartpulse-dsa`, commits strictly under operator's git name with zero AI attribution):
1. **Python-only runnable code + `CHEATSHEET.md` (1-Page Visual Cheat Sheet):** While on-screen video snippets show Pseudocode, Python, and JavaScript, the GitHub repo stays strictly **Python** (`cartpulse/` + `day-NN/`) with a 1-page complexity/memory/prompting cheat sheet.
2. **Runnable Benchmark (`bench.py`) + Unit Tests (`test_dayNN.py`):** Real timed script comparing the naive AI-written version vs the right DSA version. The exact stdout is captured and displayed live in our crisp vector `@term` scene (verified by `proofs.py`) so students see real numbers, not fake slides.
3. **2 "Audit This Buggy AI PR" Exercises (`pr-audit-1.md`, `pr-audit-2.md`):** Realistic pull requests generated by an AI agent containing subtle production traps (e.g., `list.pop(0)` inside a checkout worker, `array.includes()` inside a `for` loop, unbounded recursion on malformed JSON, unindexed composite key). Students spot the bug, estimate the scale cliff, and write the complexity-bounded prompt to fix it.
4. **Interactive Quiz (`quiz.py` + `quizzes.json`):** 5-question CLI quiz in the GitHub folder + YouTube Studio quiz JSON.
5. **Curated Practice Problems (`LEETCODE.md` — linked in description):**
   - *Spoken & description framing:* **"Check the practice links in the description. Getting the passing answer is the easy part — any AI agent can hand you working code and explain it in 5 seconds. Don't memorize solutions; use these problems to test whether you can spot the bottleneck, choose the right structure, and audit the agent's time & space trade-offs."**
6. **Companion Vertical Short (`config/tech-shorts/dsa-dayNN-*/`):** 45–55 s vertical Short in matching `constellations` style highlighting the day's sharpest benchmark/AI-bug moment and linking directly to the full long-form video & GitHub repo.

### Curated LeetCode Practice Map (By Module)

| Module | Days | Practice Problems (LeetCode) | Concept Tested |
| --- | --- | --- | --- |
| **1. Complexity, Memory & Bits** | 1–3 | Contains Duplicate (#217), Single Number (#136), Counting Bits (#338) | $O(n^2) \to O(n)$ trade-off, bitmasking |
| **2. Linear & Strings** | 4–8 | Product of Array Except Self (#238), Valid Parentheses (#20), Design Circular Queue (#622), Find the Index of the First Occurrence (#28), Repeated DNA Sequences (#187) | Contiguous arrays, ring buffers, rolling hash / KMP |
| **3. Hashing & Caching** | 9–11 | Two Sum (#1), Group Anagrams (#49), Top K Frequent Elements (#347), LRU Cache (#146), LFU Cache (#460) | Hash maps, composite keys, $O(1)$ eviction |
| **4. Sorting, Search & Windows** | 12–14 | Binary Search (#704), Koko Eating Bananas (#875), Merge Intervals (#56), Minimum Window Substring (#76), Subarray Sum Equals K (#560) | Answer-space binary search, sliding window, prefix sums |
| **5. Trees, Heaps & Ranges** | 15–20 | Validate BST (#98), Lowest Common Ancestor (#236), Kth Largest Element (#215), Find Median from Data Stream (#295), Implement Trie (#208), Range Sum Query – Mutable (#307), My Calendar I (#729) | Tree invariants, streaming heaps, tries, Fenwick/Segment & Interval trees |
| **6. Graphs & Networks** | 21–24 | Number of Islands (#200), Clone Graph (#133), Network Delay Time (#743), Course Schedule II (#210), Redundant Connection (#684), Min Cost to Connect All Points (#1584) | BFS/DFS, Dijkstra, Kahn's topo sort, Union-Find / MST |
| **7. Algorithmic Paradigms** | 25–29 | Non-overlapping Intervals (#435), Task Scheduler (#621), Subsets (#78), N-Queens (#51), Coin Change (#322), House Robber (#198), Longest Common Subsequence (#1143), Edit Distance (#72) | Greedy vs counterexamples, backtracking pruning, 1D & 2D DP |
| **8. Concurrent & At-Scale** | 30–34 | Design Bounded Blocking Queue (#1188), Snapshot Array (#1146), Random Pick Index (#398), Design In-Memory File System (#588), Design Search Autocomplete System (#642) | Concurrency, copy-on-write snapshots, reservoir sampling, at-scale indexing |

---

## 5. Production Notes for TubeForge

- **Fits existing long-form recipe:** Produced via TubeForge's `longform-tech` workflow (`docs/longform-tech.md`) with `"theme": "constellations"`, `"thumbnail": {"style": "series"}`, chapter timestamps, clean code/diagram plates (Pseudocode / Python / JS tabs), real `@term` benchmark output (captured from executing `bench.py`/`bench.js`), and companion 45–60 s Shorts extracted from each day's *"Old Engg → AI Update"* segment.
- **Anti-slop differentiation:** Every episode mixes **animated complexity/memory diagrams (`@arch`)**, **side-by-side tri-language code (`@langs`)**, **real terminal benchmark output (`@term` + `@bench`)**, and **AI-system architecture callouts** — enforced by `longform_verify.check_visual_variety()` (text cards ≤ 20% with `"teaching_quality": true`).
