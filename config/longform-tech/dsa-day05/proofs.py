"""Self-contained scene proofs for the Day 5 episode."""
import subprocess

@proof('bf9a219f40', '03c6f38ce7', '0e61b30d80', '4155471272', 'a796864512', '3c3f28a428', 'da667871e4', '7083913e82', '87758bd7f9', 'd9a6c4ec80', '41b71072cb', 'a1b0cada70', '32933a4355', '592b26d384', '791d89d539', 'c360f741b2', 'b89757f3de', '8b758b0954', 'b3fc68b2d3', '0e0e99f680', 'fa3abda03d', '910b4bc6a0', '340a3b99cc', '64228abb2c', 'bb27a3c437', '8454ed187c', 'df046f0fc8', 'b4a4f6ebb7', '0d76b4a6e4', 'a2621f96e1', '42b7acf7ec', '81ad8dab49', 'e51e8a1747', 'bf9aa1868b')
def illustrative(s):
    s.illustrative("Invented explanatory model or engineering advice; no empirical measurement.")

@proof('75bd901584', '6f180640b1')
def counts(s):
    n = 4000
    assert sum(range(n)) == n * (n - 1) // 2 == 7998000
    assert sum(1 for _ in range(n)) == 4000
    assert round(333.096) == 333 and round(0.281, 1) == 0.3
    s.sourced("333.096 ms")

@proof('62a0e5e165')
def splice(s):
    from types import SimpleNamespace as Node
    panes = s.p["panes"]
    assert panes[0]["code"].splitlines() == ["left.next = right", "right.prev = left"]
    ns = {}
    exec(panes[1]["code"], ns)
    a, b, c = Node(), Node(), Node()
    a.next, b.prev, b.next, c.prev = b, a, c, b
    ns["unlink"](b)
    assert a.next is c and c.prev is a
    js = panes[2]["code"] + "\nconst a={}, b={}, c={}; a.next=b; b.prev=a; b.next=c; c.prev=b; unlink(b); if(a.next!==c || c.prev!==a) process.exit(1);"
    import shutil, sys
    from pathlib import Path
    node = shutil.which("node")
    if node is None:
        candidates = list((Path(sys.prefix) / "lib").glob("python*/site-packages/playwright/driver/node"))
        node = str(candidates[0]) if candidates else None
    if node is None:
        raise RuntimeError("JavaScript runtime required to verify the displayed JavaScript")
    subprocess.run([node, "-e", js], check=True, capture_output=True)
    s.ran_code = True
@proof('73bc1a54cc')
def benchmark(s):
    import sys
    assert s.p["lines"][0]["cmd"] == "python bench.py"
    result = subprocess.run([sys.executable, "bench.py"], cwd=s.folder, capture_output=True, text=True, check=True).stdout
    assert "items: 4000" in result
    assert "index traversal link steps: 7998000" in result
    assert "direct traversal link steps: 4000" in result
    assert 4000 * 3999 // 2 == 7998000
    s.shows("333.096 ms", "0.281 ms")
    s.sourced("333.096 ms")
    s.ran_code = True
