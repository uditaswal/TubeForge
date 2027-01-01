---
description: 'How one expired cache entry takes a database down, and the patterns that stop it: cache aside, eviction, single flight, jitter, hot keys and consistent hashing.'
---

Your site is fine. The cache answers almost everything. Then one popular entry expires, every request for it falls through to the database in the same instant, and pages start timing out. Nothing was broken. The cache did what it was told.

This article follows Episode 4 of System Design for the AI Era, using a small invented shop called PulsePay. The timings and counts are round numbers chosen to show the arithmetic. Measure your own system.

## What a cache buys you

Say a cache answer takes 1 ms and a database answer takes 20 ms. With 90 hits and 10 misses in every 100 requests, the average is 90 × 1 + 10 × 20 = 290 ms over 100 requests, or 2.9 ms each.

Now look at the database instead. At a 99% hit rate it sees 1 request in 100. At 90% it sees 10. A drop that sounds small is ten times more database work, and an empty cache sends it everything.

Before caching anything, ask two questions. Is it read often? Is an old answer acceptable? A product description passes both. A price is read often, but an old price can cause a dispute. Never decide a payment from a cached balance.

For size, estimate on a napkin: 100,000 popular products at 2 KB each is about 200 MB, plus room for keys and bookkeeping.

## Cache aside

Look in the cache. On a miss, read the database, keep a copy and return it.

```python
cache, db_reads = {}, []
database = {"p1": "Keyboard"}

def get(key):
    if key not in cache:
        db_reads.append(key)
        cache[key] = database[key]
    return cache[key]

get("p1"); get("p1")
assert db_reads == ["p1"]
```

The catch: when the database changes, the cache still holds the old value. Every cache needs a plan for becoming wrong.

## Keeping it fresh

- **Time to live.** Store an expiry with the value. The limit is a business decision: how old may this answer be before someone is harmed?
- **Delete on write.** Write the database, then delete the entry.
- **Write through.** Write both before answering. The cache stays warm and every write pays both costs.
- **Write back.** Answer after writing the cache only. It is fast, and the write is lost if the cache dies first. Do not use it for money.
- **Versioned keys.** Put a version number in the key and bump it in the same database write. Readers ask for the new key and the old entry expires unused.

Deleting has a trap. A slow reader fetches the old price, someone writes the new one and deletes the entry, and then the slow reader stores what it read. The cache is now wrong until it expires, so keep a time limit even when you delete on write. Larger systems save the data and an outbox row together, publish the event and let a worker delete the entry, with retries.

The web has the same ideas built in: `Cache-Control: max-age` says how long a response stays good, and an `ETag` lets a browser ask whether it changed. A shared cache must never store a response that belongs to one customer.

## When the cache is full

Least recently used removes what you have not touched for the longest time. Least frequently used removes what you open least often. In Python, `OrderedDict` does the bookkeeping for the first: move a key to the end when it is read, and pop from the front when you are over size. The classic interview version is a hash map plus a doubly linked list, giving constant-time get and put.

Least recently used has a weakness. A nightly report that reads every product once pushes the popular items out. Frequency-based rules resist this, or let batch jobs skip the cache.

Traffic is usually uneven, so a small cache can catch a lot and each extra gigabyte helps less. Try a size, watch the hit rate and stop when memory stops buying anything.

## The stampede

A popular product expires while 500 requests are waiting. Each one misses and each one asks the database the same question.

**Single flight** lets one request fetch while the rest wait for its answer.

```python
import asyncio

cache, inflight, reads = {}, {}, []

async def load(key):
    reads.append(key)
    await asyncio.sleep(0.01)
    return "Keyboard"

async def get(key):
    if key in cache:
        return cache[key]
    if key not in inflight:
        inflight[key] = asyncio.ensure_future(load(key))
    try:
        cache[key] = await inflight[key]
    finally:
        inflight.pop(key, None)
    return cache[key]

async def main():
    await asyncio.gather(*(get("p1") for _ in range(500)))

asyncio.run(main())
assert reads == ["p1"]
```

This works inside one server. Across many, you need a shared lock or accept one read per server.

**Jitter** handles the other stampede. A thousand entries loaded together with the same limit expire together. Add a random amount to each limit and the expiries spread out.

**Serve stale** sends the old copy for a short grace period while one fetch runs behind. Use it only where a slightly old answer harms nobody.

A cache restart is a stampede on every key at once. Warm popular keys first, or move traffic over gradually.

## Hot keys and a dead cache

One viral product lands on one server however many you add. Write the value under several copy names and let each read pick one, at the price of updating every copy on write. A small in-process copy avoids the network trip, but each server then holds its own version.

If the whole cache is down, sending everything to the database can take that down too. Use a short cache timeout, limit how many requests may fall through, and reject the rest quickly with a clear message.

## Things that do not exist, and things that only count

If a product does not exist and you store nothing, every request reads the database again, and a bot can do that all day. Cache the fact that it is missing, briefly.

Page views are mostly writes. Add to a counter in the cache and save the total every few seconds. You lose a few seconds if the cache dies, which is fine for views and not for money.

## More than one cache server

Picking a server by `hash(key) % count` moves most keys when the count changes, so adding capacity causes a wave of misses. Consistent hashing places each server at many points on a circle and gives a key to the next server going round. Growing from four servers to five then moves only about a fifth of the keys.

## What to measure

Watch memory used, hit rate, database load, evictions and the slowest 1% together. A 99% hit rate earned on cheap keys can hide a database still struggling with the costly 1%. Alert on database load, know your hottest keys before a sale, and rehearse an empty cache on a quiet day.

Test the crowd too: send fifty threads at one key and assert there was one read. That proves behaviour inside one process only; many servers need a load test.

## Model caches

An exact cache reuses an answer only for the same request. A similar cache reuses it for a close meaning, which saves more and can answer the wrong question. Never share either between users when the answer depends on who is asking.

## Before you add a cache

1. What may be stale, and for how long?
2. What happens when the cache is empty?
3. Who fetches when a hot key expires?
4. Which number will you watch?
