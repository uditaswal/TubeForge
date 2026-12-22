# Daily DSA Series Plan — Data Structures & Algorithms for the AI Era

> **Working Title:** *DSA for the AI Era: Think Like an Engineer, Let Agents Write the Code*
> **Audience:** Software engineers refreshing classic CS fundamentals ("old engineering → AI-era updates") and newer developers who use AI coding agents daily.
> **Format:** Daily long-form deep dives (**30–60 minutes** per episode, up to 1 hour max), code-agnostic theory first, with **Pseudocode + Python + JavaScript** on-screen implementation snippets.
> **Cadence:** **30 Days · 30 Episodes · 8 Modules** (no fixed calendar dates; start on any Day 1).
> **Visual Theme & Thumbnail:** `"theme": "constellations"` (12 stars smoothly morphing Orion → Ursa Major → Cassiopeia → Cygnus → Lyra throughout each video) + `thumbnail.style = "series"` (observatory midnight + celestial gold).
> **Companion GitHub Repo:** **`cartpulse-dsa`** (*CartPulse* — e-commerce catalog & checkout engine; each day adds a runnable Python + JS implementation & real benchmark for that day's structure/algorithm).
> **Monetization / Originality Contract:** Keep plain bullet/list cards ≤ 35% of scenes (mix `@arch`, `@code`/`@langs`, `@bench`/`@table`, `@term`, `@chat`), prove every code/benchmark scene via `proofs.py`, write clean `DSA`/`AI`/`KV` in graphics (never `D-S-A`), and link the matching day's folder in `cartpulse-dsa`.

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

## 3. Complete 30-Day Curriculum (8 Modules, All Core & AI-Era DSA Topics)

### Summary by Module

| Module | Days | Topics Covered | Target Episode Length |
| --- | --- | --- | --- |
| **1. Complexity, Memory & Hardware Reality** | Days 1–3 | Big-O/Amortized, RAM/Cache Locality, Bitwise & Quantization | 40–55 min |
| **2. Linear Data Structures** | Days 4–7 | Arrays/Dynamic Arrays, Linked Lists, Stacks/Queues/Deques, Strings & Encodings | 35–50 min |
| **3. Hashing & Fast Lookup** | Days 8–10 | Hash Tables & Collisions, Sets/Maps/Bloom Filters, Caching (LRU/LFU) | 40–55 min |
| **4. Sorting, Searching & Selection** | Days 11–13 | Binary Search & Search-Space Reduction, Comparison vs Linear Sorts, Two Pointers & Sliding Windows | 35–50 min |
| **5. Trees, Heaps & Prefix Structures** | Days 14–18 | Recursion & Call Stack, Binary Trees & BSTs, Balanced Trees (AVL/Red-Black/B-Trees), Heaps & Priority Queues, Tries & Prefix Trees | 45–60 min |
| **6. Graphs & Network Algorithms** | Days 19–22 | Graph Representations & Traversals (BFS/DFS), Shortest Paths (Dijkstra/A*/Bellman-Ford), DAGs & Topological Sort, MST & Union-Find (DSU) | 45–60 min |
| **7. Algorithmic Paradigms** | Days 23–26 | Greedy Algorithms, Divide & Conquer, Backtracking & Pruning, Dynamic Programming (Memoization & Tabulation) | 45–60 min |
| **8. Modern AI-Era & At-Scale DSA** | Days 27–30 | Probabilistic & Streaming Structures, Spatial & Vector Indexes (KD-Tree/HNSW/IVF), External Memory & LSM-Trees, Capstone: Designing & Auditing Agent-Written Systems | 45–60 min |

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

### Module 2 — Linear Data Structures (Days 4–7)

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
- **Day 7 — Strings, Unicode, Immutability & Pattern Matching Concepts** *(40–50 min)*
  - *Core theory:* Immutable string concatenation ($O(n^2)$ trap), UTF-8 vs UTF-16 code units, rolling hashes (Rabin-Karp) & prefix tables (KMP) conceptually.
  - *Code examples:* String builder / join pattern and rolling-window scan in Pseudo / Py / JS.
  - *AI & Old-Engg update:* How BPE/SentencePiece tokenizers work, why character count $\neq$ byte count $\neq$ token count, and prompt-chunking boundaries in RAG.

---

### Module 3 — Hashing & Fast Lookup (Days 8–10)

- **Day 8 — Hash Functions, Hash Tables & Collision Resolution** *(45–55 min)*
  - *Core theory:* Hash distribution, load factor, chaining vs open addressing (linear probing, Robin Hood), rehashing spikes, hash-DoS worst case $O(n)$.
  - *Code examples:* Minimal hash table bucket + probing illustration in Pseudo / Py (`dict`) / JS (`Map` vs plain object).
  - *AI & Old-Engg update:* Exact prompt/TTS response caching, deduplicating training corpora, and Locality-Sensitive Hashing (LSH) for near-duplicate detection.
- **Day 9 — Sets, Frequency Maps & Canonical Key Design** *(35–45 min)*
  - *Core theory:* Membership testing $O(1)$, set algebra (union/intersection/difference), composite & immutable keys, equality vs hash contracts.
  - *Code examples:* Deduplication and composite-key indexing in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Inverted indexes for BM25 keyword search in Hybrid RAG (combining sparse lexical lookup with dense embeddings).
- **Day 10 — Caching Structures: LRU, LFU & Eviction Policies** *(45–55 min)*
  - *Core theory:* Combining Hash Map + Doubly Linked List for $O(1)$ LRU, LFU frequency buckets, TTL expiration, cache stampede, hit-rate vs memory curves.
  - *Code examples:* Clean $O(1)$ LRU cache structure in Pseudo / Py (`OrderedDict` / custom) / JS (`Map` insertion-order trick).
  - *AI & Old-Engg update:* Semantic caching for LLM queries, prefix/KV-cache eviction in inference servers, and embedding cache layers.

---

### Module 4 — Sorting, Searching & Selection (Days 11–13)

- **Day 11 — Binary Search & Monotonic Search-Space Reduction** *(35–45 min)*
  - *Core theory:* $O(\log n)$ halving invariant, lower/upper bounds, searching over *answer spaces* (not just arrays), integer-overflow & off-by-one invariants.
  - *Code examples:* Standard & predicate-based binary search template in Pseudo / Py (`bisect`) / JS.
  - *AI & Old-Engg update:* Binary search for optimal batch size / GPU memory fit, latency SLA threshold tuning, and token-budget truncation.
- **Day 12 — Sorting Algorithms: Comparison Bounds vs Linear-Time Sorts** *(45–55 min)*
  - *Core theory:* Why comparison sorts cannot beat $\Omega(n \log n)$, Merge Sort vs Quick Sort vs Timsort (stability, in-place, worst-case pivots), Counting/Radix Sort $O(n + k)$.
  - *Code examples:* Merge vs partition concept + language built-in comparator stability in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Reranking retrieved RAG documents, top-$p$ (nucleus) sampling sorting logits, and why stability matters when combining multi-signal rankings.
- **Day 13 — Two Pointers, Sliding Windows & Prefix Sums** *(35–45 min)*
  - *Core theory:* Turning $O(n^2)$ nested scans into $O(n)$ single-pass sweeps, fixed vs variable windows, prefix-sum $O(1)$ range queries.
  - *Code examples:* Sliding window & prefix sum patterns in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Sliding-window rate limiters for LLM APIs, overlapping document chunking in RAG, and cumulative probability distributions (CDF) for token sampling.

---

### Module 5 — Trees, Heaps & Prefix Structures (Days 14–18)

- **Day 14 — Recursion, Call Stacks & Tree Traversal Models** *(40–50 min)*
  - *Core theory:* Stack frames, recursion depth limits, tail recursion, converting recursion to explicit stacks, Pre/In/Post-order & Level-order semantics.
  - *Code examples:* Recursive vs iterative DFS/BFS tree walk in Pseudo / Py / JS.
  - *AI & Old-Engg update:* AST walking for AI code-indexing tools, recursive JSON/HTML chunkers, and preventing stack overflow in agent-generated parsers.
- **Day 15 — Binary Trees & Binary Search Trees (BST)** *(40–50 min)*
  - *Core theory:* Ordered hierarchy, $O(h)$ search/insert/delete, why unbalanced BSTs degrade to $O(n)$ linked lists on sorted input.
  - *Code examples:* BST lookup/insert invariant in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Decision trees and Gradient Boosted Trees (XGBoost/LightGBM)—still unbeaten on tabular data—and why tree depth controls latency & overfitting.
- **Day 16 — Self-Balancing Trees: AVL, Red-Black & B/B+ Trees** *(50–60 min)*
  - *Core theory:* Height invariants ($O(\log n)$ guaranteed), rotations conceptually, why RAM uses Red-Black trees while **disks & databases use wide B+ Trees** (page alignment).
  - *Code examples:* Conceptual rotation & B-Tree node fan-out simulation in Pseudo / Py / JS.
  - *AI & Old-Engg update:* How Postgres (`pgvector` metadata indexes) and SQLite B-Trees actually execute your app's queries alongside vector lookups.
- **Day 17 — Heaps, Priority Queues & Top-$K$ Selection** *(45–55 min)*
  - *Core theory:* Complete binary tree stored in a flat array, heapify $O(n)$ vs push/pop $O(\log n)$, streaming Top-$K$ in $O(n \log k)$ time & $O(k)$ space.
  - *Code examples:* Array-backed binary heap + bounded Top-$K$ in Pseudo / Py (`heapq`) / JS (minimal binary heap).
  - *AI & Old-Engg update:* **Top-$K$ token sampling**, **Beam Search** decoding, priority job scheduling for multi-agent queues, and vector-search candidate queues.
- **Day 18 — Tries, Radix Trees & Prefix Matching** *(40–50 min)*
  - *Core theory:* $O(L)$ lookup independent of dictionary size $N$, memory explosion of naive tries vs compressed Radix/Patricia trees.
  - *Code examples:* Trie node insert/prefix-check in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **RadixAttention (SGLang)** prefix-tree KV-cache reuse across shared system prompts, tokenizer vocabularies, and autocomplete/router matching.

---

### Module 6 — Graphs & Network Algorithms (Days 19–22)

- **Day 19 — Graph Representations & Traversals (BFS / DFS)** *(45–55 min)*
  - *Core theory:* Adjacency list $O(V + E)$ vs adjacency matrix $O(V^2)$, directed/undirected, weighted/unweighted, cycle detection, connected components.
  - *Code examples:* Adjacency list + BFS/DFS with `visited` set in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Knowledge Graphs & **GraphRAG**, codebase dependency graphs, and preventing infinite loops in multi-agent state graphs.
- **Day 20 — Shortest Paths: BFS, Dijkstra, Bellman-Ford & A\*** *(50–60 min)*
  - *Core theory:* Unweighted (BFS) vs non-negative weights (Dijkstra $O((V+E)\log V)$) vs negative weights (Bellman-Ford $O(VE)$) vs heuristic-guided search (**A\***).
  - *Code examples:* Dijkstra with priority queue + A\* heuristic hook in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Tree-of-Thoughts / Monte Carlo Tree Search (MCTS) reasoning, cost/latency-aware LLM model routing, and agent planning search.
- **Day 21 — DAGs, Topological Sort & Dependency Scheduling** *(40–50 min)*
  - *Core theory:* Directed Acyclic Graphs, in-degree Kahn's algorithm $O(V + E)$ vs DFS post-order, cycle rejection, critical path length.
  - *Code examples:* Kahn's topological sort in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **Autograd computation graphs** (PyTorch/JAX), LLM workflow/agent orchestrators (LangGraph, Airflow, build pipelines), and parallel tool execution.
- **Day 22 — Minimum Spanning Trees & Disjoint Set Union (Union-Find)** *(45–55 min)*
  - *Core theory:* Union-Find with path compression + union by rank ($O(\alpha(n)) \approx O(1)$), Kruskal's & Prim's MST concepts.
  - *Code examples:* Compact Union-Find class in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Entity resolution & clustering duplicate records/documents before RAG ingestion, hierarchical clustering, and network topology optimization.

---

### Module 7 — Algorithmic Paradigms (Days 23–26)

- **Day 23 — Greedy Algorithms & When Local Choices Fail** *(40–50 min)*
  - *Core theory:* Greedy-choice property, optimal substructure, interval scheduling, Huffman coding, and classic counterexamples where greedy fails.
  - *Code examples:* Interval scheduling & greedy selection in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **Greedy decoding** ($T = 0$) vs Beam Search/sampling in LLMs, BPE tokenizer merges, and greedy context-window packing.
- **Day 24 — Divide & Conquer and Master Theorem Intuition** *(40–50 min)*
  - *Core theory:* Split → solve independently → combine; recurrence intuition ($T(n) = aT(n/b) + f(n)$); parallelism advantages.
  - *Code examples:* Divide-and-conquer reduction pattern in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Map-Reduce summarization over huge documents, tensor/pipeline parallelism across GPUs, and Strassen/tiled matrix multiplication.
- **Day 25 — Backtracking, State-Space Search & Pruning** *(45–55 min)*
  - *Core theory:* Exponential $O(b^d)$ search trees, constraint propagation, branch-and-bound pruning, why early pruning beats faster CPUs.
  - *Code examples:* Clean choose → explore → unchoose template with pruning guard in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Constrained/structured JSON decoding (grammar-guided token masking), agentic plan-and-backtrack recovery, and test-case synthesis.
- **Day 26 — Dynamic Programming: Overlapping Subproblems Without Fear** *(50–60 min)*
  - *Core theory:* Identifying state + transition, Top-Down (memoization) vs Bottom-Up (tabulation), space-optimization rolling arrays ($O(n^2) \to O(n)$).
  - *Code examples:* Memoized vs tabulated edit-distance / knapsack skeleton in Pseudo / Py / JS.
  - *AI & Old-Engg update:* **KV-Cache IS Dynamic Programming** (memoizing past key/value projections so generation drops from $O(L^3)$ to $O(L^2)$), Viterbi/CTC speech alignment, and diff algorithms.

---

### Module 8 — Modern AI-Era & At-Scale DSA (Days 27–30)

- **Day 27 — Probabilistic & Streaming Data Structures** *(45–55 min)*
  - *Core theory:* Trading exactness for tiny memory: **Bloom Filters** (membership), **HyperLogLog** (cardinality), **Count-Min Sketch** (frequency), **Reservoir Sampling**.
  - *Code examples:* Compact Bloom Filter & Reservoir Sampling in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Web-scale training-data deduplication (MinHash), streaming telemetry/token analytics, and sampling massive evaluation datasets in $O(k)$ RAM.
- **Day 28 — Spatial & Vector Search Indexes (KD-Tree, IVF, PQ, HNSW)** *(50–60 min)*
  - *Core theory:* Curse of dimensionality (why KD-Trees fail at 1,536 dimensions), Exact $O(ND)$ brute force vs Approximate Nearest Neighbor (ANN): **IVF** (clustering), **Product Quantization (PQ)**, and **HNSW** (layered navigable small-world graphs), recall vs latency trade-offs.
  - *Code examples:* Cosine similarity brute-force vs conceptual IVF/HNSW graph hop in Pseudo / Py / JS.
  - *AI & Old-Engg update:* The exact engine inside Pinecone, Qdrant, Milvus, FAISS, and `pgvector` powering every production RAG system.
- **Day 29 — External Memory, LSM-Trees, Write-Ahead Logs & Append-Only Design** *(45–55 min)*
  - *Core theory:* When data doesn't fit in RAM: sequential I/O vs random I/O, **LSM-Trees** (MemTable + SSTables + compaction + Bloom filters), Write-Ahead Logs (WAL).
  - *Code examples:* Mini append-only log + in-memory index + compaction loop in Pseudo / Py / JS.
  - *AI & Old-Engg update:* Why RocksDB, Kafka, SQLite WAL, and vector-DB write paths use LSM/append-only designs for high-throughput event and embedding ingestion.
- **Day 30 — Capstone: How to Spec, Prompt & Audit AI Agents Using DSA** *(50–60 min)*
  - *Core theory:* The Master Decision Matrix (Problem shape → Data Structure → Complexity Budget → Failure Mode).
  - *Walkthrough:* Taking 3 real AI-agent-generated PRs (a slow RAG deduplicator, an unbounded agent queue, an $O(n^2)$ transcript aligner), diagnosing complexity bottlenecks, and writing the exact DSA-grounded prompt that fixes them.
  - *Takeaway:* A reusable 1-page **DSA Spec & PR Review Cheat Sheet** for engineers working with AI coding agents.

---

## 4. Production Notes for TubeForge

- **Fits existing long-form recipe:** Can be produced using TubeForge's `longform-tech` / `docu` workflow (`docs/longform-tech.md`) with chapter timestamps, clean code/diagram plates (Pseudocode / Python / JS tabs), and companion 45–60 s Shorts + 6–9 card social carousels (`docs/carousel.md`) extracted from each day's *"Old Engg → AI Update"* segment.
- **Anti-slop differentiation:** Every episode mixes **animated complexity/memory diagrams**, **side-by-side tri-language code highlights**, and **real AI-system architecture callouts**—delivering clear, original educational commentary rather than generic slide decks.
