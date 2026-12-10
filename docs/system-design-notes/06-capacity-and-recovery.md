# Capacity and recovery

> Turn rough demand estimates into a server count you can defend.  
> Choose signals that show what guests are experiencing.  
> Set recovery targets and rehearse restoring a service.

## Estimate how many servers you need

A hotel schedules clerks for the busiest check-in period and asks how it would cope if a desk closed. Capacity planning estimates the resources needed to serve a workload within a target. Requests per second measure demand, while throughput measures how much work can complete. A daily average hides bursts. Extra capacity costs money, but running at the limit leaves little room for failures, slow requests or deployments.

Suppose the app sees 8,640,000 requests in a day. Divide by 86,400 seconds to get 100 requests per second on average. Assume a peak four times that for this example. Suppose a representative load test meets the latency target at 100 requests per second per instance. Planning at 80 requests per second leaves a rough margin in this scenario. Five healthy instances can serve the projected peak, so six tolerate the loss of one. If the app must tolerate losing a zone, count the capacity in the remaining zones and account for any shared database limit. A pod is a Kubernetes unit that runs one or more containers. Translate an application-instance count to pods only after you know the deployment model.

Run [capacity.py](code/capacity.py) to change the peak factor and see what it does to the count and estimated daily response traffic. Bandwidth and storage calculations need their own assumptions. Egress may include overhead and retries. Stored booking data may need indexes, replicas and backups.

```python
from math import ceil

daily_requests = 8_640_000
peak_rps = daily_requests / 86_400 * 4
planned_instance_rps = 80
healthy_instances = ceil(peak_rps / planned_instance_rps)
response_bytes = 2_000
print("peak requests/s:", peak_rps)
print("instances with one spare:", healthy_instances + 1)
print("response GB/day:", daily_requests * response_bytes / 1_000_000_000)
```

**Ask your infra team.** What workload produced the instance budget, and what saturates first in a failover-sized load test?

## Observe guest outcomes

A hotel manager reads a count of waiting guests, a check-in log and the route one delayed guest took through the lobby. Observability is the ability to infer what a system is doing from signals it emits. Metrics summarize trends, logs record events, and traces connect steps across a request. Instrumentation takes storage and effort. Fine-grained tags and excessive logging add cost. Track outcomes without exposing guest data.

Watch latency, traffic, errors and saturation. For a booking, measure successful confirmed reservations and look for an age increase in the confirmation queue. If booking latency grows, traces can show whether it is waiting on database connections or the database itself. See [Google SRE’s monitoring chapter](https://sre.google/sre-book/monitoring-distributed-systems/).

Run [signals.py](code/signals.py). The average hides the slowest synthetic case. With few samples, the nearest-rank 95th percentile is a coarse statistic.

```python
from math import ceil
from statistics import mean

latencies_ms = sorted([40, 42, 50, 52, 300])
print("mean:", mean(latencies_ms))
print("p95 nearest rank:", latencies_ms[ceil(0.95 * len(latencies_ms)) - 1])
```

**Ask your infra team.** Which dashboard or trace distinguishes failed booking confirmations from delayed email?

## RTO, RPO, backups and failover

A hotel can reopen at a standby desk and pull an earlier ledger copy from a safe. The recovery time objective (RTO) is the target time to restore a capability. The recovery point objective (RPO) is the acceptable data-loss window measured backward from the disruption. A backup is a recoverable historical copy. Failover routes service to a standby. A replica may offer a faster handover, but it can copy accidental deletion too. Historical backups let you recover an earlier state, and restoration can take longer.

Practice restoring to an isolated environment. Verify records and compare payments with reservations before reopening writes. During failover, block the old writer from accepting further writes so two copies cannot both confirm the same room. [recovery_targets.py](code/recovery_targets.py) calculates observed recovery time and data-loss window from example timestamps in minutes.

```python
last_recoverable, outage, restored = 57, 60, 78
rpo, rto = 5, 15
print("data-loss minutes, meets aim:", outage - last_recoverable,
      outage - last_recoverable <= rpo)
print("recovery minutes, meets aim:", restored - outage, restored - outage <= rto)
```

**Ask your infra team.** When did a restore drill last meet both targets, and which steps needed manual intervention?
