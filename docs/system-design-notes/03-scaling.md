# Scaling

> Choose between a bigger machine and more machines.  
> Route requests across interchangeable workers.  
> Reduce repeated work with caches and a content delivery network.

## Scale up or scale out

A corner shop can replace a slow checkout with a faster one or open extra lanes. Vertical scaling gives one machine more resources, such as memory or CPU. Horizontal scaling adds instances and spreads work across them. A bigger machine may buy time with little application change, but there is a ceiling and resizing can interrupt service. Extra lanes give you more placement and redundancy options, but the work must be divisible and a shared database may still cap throughput.

Measure requests completed within the latency target before and after a change. In [scaling_choices.py](code/scaling_choices.py), the two upgrades produce the same capacity because they share a stock lookup limit. The inputs are teaching values. Change the lookup limit and compare the designs again.

```python
stock_lookups_per_second = 70
for choice, lanes, per_lane in [("today", 1, 40), ("up", 1, 90), ("out", 2, 40)]:
    print(choice, min(lanes * per_lane, stock_lookups_per_second))
```

**Ask your infra team.** Which resource saturates first at the target request mix, and what does it cost to increase that resource?

## Stateless workers and load balancing

At a hotel, any clerk can take over if the current reservation state is in the shared ledger. A stateless worker keeps no local history that is required to serve the next request. A load balancer chooses an eligible backend for each request. Interchangeable workers make replacement and scale-out easier, at the cost of extra calls to shared storage when a request needs durable state.

A health check decides whether a backend should receive new calls. A shallow check can pass while booking fails, and an overly strict check can remove every backend during a shared dependency fault. Pick checks that reflect what each instance can do. Round robin takes turns, which works best when requests cost similar amounts. Routing based on active requests can help if work times vary.

In [load_balancing.py](code/load_balancing.py), the second desk can look up the same guest as the first. Remove one healthy desk and see what happens.

```python
from itertools import cycle

desks = {"A": True, "B": False, "C": True}
ledger = {"G1": 24}
routes = cycle(desk for desk, ready in desks.items() if ready)
for guest in ("G1", "unknown", "G1"):
    print(next(routes, "busy"), ledger.get(guest))
```

**Ask your infra team.** Can any healthy instance handle my next request after an instance dies, and how do you drain connections during a rollout?

## Cache and CDN

The hotel keeps a brochure at reception and stocks the same brochures at nearby tourist desks. A cache stores a reusable result so the next reader can skip work. A content delivery network (CDN) serves content through distributed locations, often with edge caches. A time to live (TTL) sets how long a cached value may be reused before checking for a fresh one. This saves origin requests and can shorten network trips. Someone can still receive an old brochure until expiry or invalidation.

Use versioned URLs for public photos so a replacement gets a new cache key. Include relevant language or currency in keys when results vary by those fields. Keep guest-specific confirmations out of shared caches. When a cached room count expires, concurrent lookups may all hit the database. Combining simultaneous refreshes or varying expiry can reduce the burst. The database still decides whether you can confirm a room.

Run [cache_and_cdn.py](code/cache_and_cdn.py) to see a local hit, a distant edge miss, and expiry. Each edge dictionary is an independent cache. Production HTTP caches apply additional rules for freshness, revalidation and variants.

```python
origin = {"rooms.jpg": "photo v1"}
edges = {"north": {}, "south": {}}
ttl = 5
for region, now in [("north", 0), ("north", 2), ("south", 2), ("north", 5)]:
    cache = edges[region]
    value, expiry = cache.get("rooms.jpg", (None, -1))
    hit = now < expiry
    if not hit:
        value = origin["rooms.jpg"]
        cache["rooms.jpg"] = (value, now + ttl)
    print(region, value, "edge" if hit else "origin")
```

**Ask the AI.** For public photos, quoted prices and guest details, propose the cache key, expiry rule and response when the origin is unavailable. Explain how each choice affects freshness and privacy.
