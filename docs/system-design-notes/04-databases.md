# Databases

> Choose a data model using real access patterns.  
> Keep the last room safe with a transaction and a constraint.  
> Compare copies, partitions, storage layouts and specialist stores.

## SQL and NoSQL

A hotel’s room ledger has columns and rules. Its guest preferences could fit in flexible cards, each with different fields. A relational database arranges records in tables with relationships, commonly queried with Structured Query Language (SQL). NoSQL covers models such as documents, keys and values, or graphs. A flexible document can keep related information together, though duplicated facts need coordinated updates. A relational join works across tables, though the layout and indexes still need attention. Check each engine’s transaction guarantees.

Run [data_models.py](code/data_models.py) to compare a row and a nested document. Which layout suits searching by preference across guests?

```python
import json
import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE guests(id INTEGER PRIMARY KEY, name TEXT)")
db.execute("INSERT INTO guests VALUES (?, ?)", (7, "Asha"))
print(db.execute("SELECT name FROM guests WHERE id = ?", (7,)).fetchone())
print(json.loads('{"7": {"name": "Asha", "prefs": ["quiet"]}}')["7"])
```

**Ask your infra team.** Which queries and cross-record rules must this model support?

## Transactions and ACID

The cashier records a booking and its receipt together. A transaction commits or aborts a group of operations as one unit. ACID describes four properties. Atomicity makes the group all-or-nothing. Consistency preserves declared rules if the operations and constraints are correct. Isolation controls what concurrent transactions can see and change. Durability preserves committed data within the system’s failure guarantees. Stronger guarantees can bring waits, retries or extra write latency.

In [transaction.py](code/transaction.py), a duplicate room-night aborts the paired receipt. The in-memory database demonstrates atomicity and a constraint. Durable storage and concurrent behavior need separate tests.

```python
import sqlite3

db = sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE rooms(night TEXT, room INTEGER, UNIQUE(night, room));
CREATE TABLE receipts(guest TEXT);
INSERT INTO rooms VALUES ('Friday', 12);
""")
try:
    with db:
        db.execute("INSERT INTO receipts VALUES ('Asha')")
        db.execute("INSERT INTO rooms VALUES ('Friday', 12)")
except sqlite3.IntegrityError:
    print("room taken")
assert db.execute("SELECT count(*) FROM receipts").fetchone() == (0,)
```

**Ask your infra team.** Which isolation level and constraints protect concurrent bookings? Which errors should the caller retry?

## Indexes

A room-number card catalogue points staff to a ledger entry without a full read. A database index is an extra structure for locating rows. Reads that match the index can save work. Inserts, deletes and updates also need to maintain it, which costs storage and time. Run [index_plan.py](code/index_plan.py) to compare the query plan before and after indexing.

```python
import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE bookings(room INTEGER, guest TEXT)")
query = "EXPLAIN QUERY PLAN SELECT guest FROM bookings WHERE room = 12"
print(db.execute(query).fetchone()[-1])
db.execute("CREATE INDEX room_lookup ON bookings(room)")
print(db.execute(query).fetchone()[-1])
```

**Ask the AI.** Which predicates, sort orders and write costs matter for this proposed index?

## Replication, sharding and CAP

A copy of the ledger at another desk is a replica. Assigning each branch a separate ledger is sharding, where each node owns a subset of data. Copies support recovery or shared read load, though asynchronous copies may lag. Shards spread load but add routing, moves and cross-shard coordination. A popular hotel may become a hot shard.

A network partition stops nodes from communicating. CAP says you cannot guarantee both linearizable behavior (reads see writes as if there were one up-to-date copy) and availability (every request to a functioning node eventually receives a successful response under the model) during a partition. A desk disconnected from the authoritative ledger can decline confirmation or accept locally and risk conflicting assignments. It may still show an older brochure. Run [replicas_and_shards.py](code/replicas_and_shards.py), then refresh the replica and enable the link.

```python
shards = {"east": {"room12": "free"}, "west": {}}
primary = shards["east"]
replica = primary.copy()
primary["room12"] = "booked"
link_up = False
print("replica:", replica["room12"])
print("confirm:", primary["room12"] if link_up else "unavailable")
```

**Ask your infra team.** Which operations may read stale data, and which shard key keeps most bookings local?

## Storage engines and specialist stores

One shop files updates into sorted ledger pages. Another appends receipts and sorts or merges them later. A storage engine determines how records live on disk. B-trees maintain ordered pages for lookups and ranges, with updates that may split pages. Log-structured merge trees buffer writes and merge sorted runs. Compaction costs background input/output and reading may touch multiple runs.

A specialist store optimizes a dominant access pattern. A search index is the hotel’s word-to-brochure catalogue. A time-series store organizes measurements by time, like rounds of meter readings. A graph store follows relationships, like referral chains between guests. Adding a specialist copy can improve those reads while adding synchronization and rebuild work. [storage_access.py](code/storage_access.py) models ordered lookup, append and merge, keyword search, time windows and referral traversal.

```python
from bisect import bisect_left

rooms = [11, 12, 18]
print("rooms from 12:", rooms[bisect_left(rooms, 12):])
updates = [(12, "open"), (18, "open"), (12, "booked")]
print("merged:", sorted(dict(updates).items()))
catalogue = {"pool": [12, 18], "quiet": [18]}
print("pool and quiet:", set(catalogue["pool"]) & set(catalogue["quiet"]))
readings = [(9, 8), (10, 11), (11, 25)]
print("peak since 10:", max(value for hour, value in readings if hour >= 10))
referrals = {"Asha": ["Ben", "Chen"], "Ben": ["Dina"]}
print("two hops:", [guest for friend in referrals["Asha"]
                    for guest in referrals.get(friend, [])])
```

**Ask your infra team.** Can the main database meet this query target, and how will you rebuild any derived store from the authoritative data?
