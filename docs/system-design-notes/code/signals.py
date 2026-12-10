from math import ceil
from statistics import mean

latencies_ms = sorted([40, 42, 50, 52, 300])
print("mean:", mean(latencies_ms))
print("p95 nearest rank:", latencies_ms[ceil(0.95 * len(latencies_ms)) - 1])
