# Services and queues

> Pick boundaries where independent operation earns its cost.  
> Make messages readable to different versions of the software.  
> Bound retries, duplicate effects and excess traffic.

## Monolith or microservices

One corner shop can have distinct checkout and stock teams inside the same building. A modular monolith deploys its modules together. Microservices deploy separately and talk over a network. A single deployment keeps calls and some transactions local, but it couples release and scaling decisions. Separate deployments can isolate ownership and load, while introducing partial failures, tracing, network latency and cross-service consistency.

Start by naming who owns inventory and who owns customer notifications. A logical module boundary lets you answer this before paying for a network boundary. Run [service_boundary.py](code/service_boundary.py). The local call succeeds while the simulated remote call can time out. In a real timeout, the remote work may already have completed.

```python
def inventory(room):
    return room == 12

def remote_inventory(room, connected):
    if not connected:
        raise TimeoutError("inventory response unknown")
    return inventory(room)

print("local:", inventory(12))
try:
    print(remote_inventory(12, connected=False))
except TimeoutError as error:
    print(error)
```

**Ask your infra team.** Which independent scaling, ownership or failure-isolation requirement pays for the split?

## REST, gRPC, encoding and versioning

A guest can request a particular booking record or ask the desk to perform a named action. A REST-style HTTP interface exposes resources through a uniform interface, such as reading `/bookings/17` with GET. gRPC defines named remote methods and message types, commonly using Protocol Buffers. Encoding turns data into bytes that can travel or be stored. Versioning lets callers and servers change the contract while they deploy at different times.

JSON is readable in logs and familiar to web clients. A schema-based binary format can be compact and generate typed clients, with extra tooling and compatibility rules. A new optional field can coexist with old clients that ignore it. Deleting or changing the meaning of a field can require a new contract. In [message_contract.py](code/message_contract.py), both readers accept one encoded response. The local functions model compatibility across versions.

```python
import json

message = {"id": 17, "status": "confirmed", "room": 12}
wire = json.dumps(message).encode("utf-8")
decoded = json.loads(wire)
print("old client:", decoded["status"])
print("new client:", decoded.get("room", "unassigned"))
```

**Ask the AI.** Sketch the REST resource and gRPC method. Show what an older client sees after the proposed change and test the missing-field case.

## Queues, retries and idempotency

Reception drops a confirmation slip in a tray for the back office. A queue buffers pending work so callers and workers can run at different rates. A retry attempts work again after a transient failure or uncertain result. Idempotency means repeating a request has the same intended effect as performing it once. The tray absorbs a burst, but old slips can pile up and delivery may repeat. Measure the age of the oldest item and decide when an item is too old to process.

Give attempts deadlines and retry caps. Increase delays between retries and add randomness, called jitter, so clients avoid retrying together. Route permanently failing items for inspection after a bounded number of attempts. A worker should acknowledge a message after it has committed its effects. With a durable deduplication key, a second delivery returns the saved result. External side effects need their own protection, such as a payment provider that recognizes the same key.

Run [queue_retries.py](code/queue_retries.py). A first attempt fails before recording the effect. The retried delivery and the duplicate produce one recorded effect in this process. The example prints the delay without sleeping. Real retry schedulers add jitter and enforce the deadline.

```python
from collections import deque

pending = deque([("booking-17", 1), ("booking-17", 1)])
receipts = {}
temporary_fault = True
attempt_limit = 2
while pending:
    key, attempt = pending.popleft()
    if key in receipts:
        print("replay:", receipts[key])
        continue
    if temporary_fault:
        temporary_fault = False
        if attempt < attempt_limit:
            pending.appendleft((key, attempt + 1))
            print("retry after seconds:", 2 ** (attempt - 1))
        continue
    receipts[key] = "confirmation recorded"
    print("processed:", receipts[key])
assert len(receipts) == 1
```

**Ask your infra team.** What happens if a worker dies after the effect succeeds and before the acknowledgement?

## Rate limiting

The corner shop accepts a fixed number of advance orders per customer per minute. A rate limiter admits attempts according to a quota. It protects shared resources and can keep one caller from taking every slot. A strict quota also rejects legitimate bursts. Scope it by account and operation, and decide whether the system rejects or relaxes the quota if its counter is unavailable.

[rate_limit.py](code/rate_limit.py) uses a fixed time window. Requests near adjoining window boundaries can pass in quick succession. A token bucket can allow a specified burst while keeping a longer-term rate.

```python
from collections import Counter

used = Counter()
for second in (58, 59, 59, 60, 60):
    key = ("guest-17", second // 60)
    allowed = used[key] < 2
    if allowed:
        used[key] += 1
    print(second, allowed)
```

**Ask your infra team.** Which limits are per account and which protect the whole service? When should a client wait before trying again?
