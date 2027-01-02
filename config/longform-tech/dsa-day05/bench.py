"""Local linked-list lab. Timings describe this run, not a universal speed ratio."""
from dataclasses import dataclass
from time import perf_counter

@dataclass(slots=True, eq=False)
class Node:
    value: int
    prev: 'Node | None' = None
    next: 'Node | None' = None

class LinkedList:
    def __init__(self):
        self.head = self.tail = None
        self.size = 0

    def append(self, value):
        node = Node(value, self.tail)
        if self.tail is None:
            self.head = node
        else:
            self.tail.next = node
        self.tail = node
        self.size += 1
        return node

    def remove(self, node):
        """Remove a node known to belong to this list; callers own membership checks."""
        if node.prev is None:
            self.head = node.next
        else:
            node.prev.next = node.next
        if node.next is None:
            self.tail = node.prev
        else:
            node.next.prev = node.prev
        node.prev = node.next = None
        self.size -= 1

    def values(self):
        node = self.head
        while node is not None:
            yield node.value
            node = node.next

def build(n):
    linked = LinkedList()
    handles = [linked.append(i) for i in range(n)]
    return linked, handles

def scan_indexed(linked):
    total = 0
    for i in range(linked.size):
        node = linked.head
        for _ in range(i):
            node = node.next
        total += node.value
    return total

def scan_direct(linked):
    return sum(linked.values())

def run():
    n = 4000
    linked, _ = build(n)
    results = []
    for label, fn in (("restart at head for each index", scan_indexed),
                      ("follow each next link once", scan_direct)):
        start = perf_counter()
        result = fn(linked)
        elapsed = (perf_counter() - start) * 1000
        assert result == n * (n - 1) // 2
        results.append((label, elapsed))
    print(f"items: {n}")
    print(f"index traversal link steps: {n * (n - 1) // 2}")
    print(f"direct traversal link steps: {n}")
    for label, elapsed in results:
        print(f"{label}: {elapsed:.3f} ms")
    print("timings vary by machine and run; construction excluded")

if __name__ == '__main__':
    run()
