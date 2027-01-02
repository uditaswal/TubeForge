# Linked lists and the cost of finding a node

A linked list keeps order through references. Its cheap local changes matter only after the program has reached the right place. The examples here are illustrative; the lab output is a local measurement.

## Singly linked lists

Each node holds a value and a next link. A head reference starts traversal. Inserting at the head is O(1), as is appending when a tail is maintained. Access by index and search are O(n) in the worst case. To remove a known interior node in O(1), a singly linked list also needs its predecessor. Removing the tail without the predecessor may require a scan.

## Doubly linked and circular lists

A doubly linked node adds a previous link. Given a valid member handle, reconnect both neighbours to unlink an interior node. Update the head or tail at the boundaries and both for a singleton. A stale handle or a node from another list needs a defined ownership policy.

A circular list returns to its start rather than reaching an empty link. Stop after returning to the start, or use a reliable count. A sentinel can simplify boundary handling, but is not a data item. A circular linked list is not the same representation as a circular array.

## Traversal and the memory system

Nodes can be allocated separately. Following a link depends on reading the current node, and scattered nodes can make cache locality worse. Python lists store contiguous references; referenced objects may still be scattered. Measure the workload rather than assuming a universal performance ratio.

In the local lab, 4,000 items require 7,998,000 link advances if every index starts at the head, versus 4,000 for a direct walk, counting the final advance to the empty link. One run took 333.096 ms and 0.281 ms respectively, excluding construction. This compares algorithms on the same list and does not isolate cache misses. Your timings will vary.

## LRU and the audit

An LRU design can map each key to a doubly linked node and order those nodes by recency. A hit finds the node through the map, unlinks it and places it at the recent end. Eviction must remove the corresponding map entry. Hash lookup is expected O(1) under suitable assumptions, with O(n) worst case; the splice is O(1) given a valid handle. Storage is O(n).

Ask an agent to specify capacity, invariants, membership, concurrency, and failure handling. Review repeated head scans, both directions of every link, empty and singleton cases, circular termination and map/list consistency.

## Try it

The local `cartpulse-dsa/day-05` folder contains `bench.py`, tests, a cheat sheet, two PR exercises, a quiz and practice links. Run `python bench.py` and `python -m unittest test_day05` from that folder. The GitHub folder is not published until the companion repository is pushed.
