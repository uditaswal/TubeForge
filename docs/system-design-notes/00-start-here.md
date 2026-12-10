# Start here

> Follow the video with a hotel booking system in mind.  
> Run the examples and change one assumption at a time.  
> Use the glossary to prepare questions for design reviews and interviews.

## Study with a pencil and a terminal

Imagine you manage a hotel. You can ask an assistant to write a check-in form, but you still have to decide who can give out the last room, what happens when the ledger is unavailable, and who takes calls if a release fails. System design is the work of making those choices across software, data, and the people who run them. More machinery can buy capacity or isolation. Each piece also adds a failure mode and a maintenance cost.

Watch a chapter, pause at a decision, and write down what you would promise a guest. Open the matching note and run its example with Python 3, for instance `python3 code/design_hypothesis.py` from this folder. Each fenced Python block has a matching file under `code/`. The examples use the standard library and local sample data. Their output illustrates a mechanism or a calculation. Any traffic, timing, and cost inputs are examples to replace with your own evidence.

## Choose your route

| If you want to… | Read in this order |
| --- | --- |
| Follow the video | [Big picture](01-the-big-picture.md) → [Shipping](02-shipping-safely.md) → [Scaling](03-scaling.md) → [Data](04-databases.md) → [Services](05-services-and-queues.md) → [Capacity and recovery](06-capacity-and-recovery.md) |
| Design a feature at work | [Hotel booking](07-design-a-hotel-booking-app.md) → [Infra discussion](08-talking-to-your-infra-team.md) |
| Prepare for an interview | [Cheatsheet](09-interview-cheatsheet.md) → [Quiz and exercises](10-quiz-and-exercises.md) |

Treat a design hypothesis like the manager’s guess that a second check-in desk will cut the wait. It is a claim you can test under stated conditions. An early estimate is cheap to revise. Confidence takes measurements and a workload you can explain. Run [the hypothesis example](code/design_hypothesis.py), then change the observed value to 250 and explain why the result changes.

```python
target_ms, observed_ms = 250, 310
print("within target:", observed_ms <= target_ms)
```

**Ask the AI.** Give me a test that could disprove my claim, with sample size, traffic mix and a user-visible pass threshold. List the missing inputs separately.

## Glossary of 40 terms

| Term | Plain definition and where to go next |
| --- | --- |
| 1. System design | Choosing components, data rules and failure behavior. Start above. |
| 2. Reliability | Keeping promises under expected conditions. See [big picture](01-the-big-picture.md). |
| 3. Scalability | Handling more work by adding suitable capacity. See [scaling](03-scaling.md). |
| 4. Maintainability | How readily someone can understand, change and operate a system. See [big picture](01-the-big-picture.md). |
| 5. Latency | Time to complete an operation. |
| 6. Throughput | Completed work per time unit. |
| 7. p95 | A latency value at or below which roughly 95% of observations fall. |
| 8. SLO | Service level objective, a measurable reliability target. |
| 9. Canary | Release exposed to a limited cohort first. See [shipping](02-shipping-safely.md). |
| 10. Feature flag | A setting that switches a behavior on or off independently of deployment. |
| 11. Rollback | Returning to an earlier version or behavior. |
| 12. Vertical scaling | Giving one machine more resources. |
| 13. Horizontal scaling | Adding machines or application instances. |
| 14. Stateless worker | A worker that can serve a request without remembering earlier ones locally. |
| 15. Load balancer | Routes traffic among backends. |
| 16. Cache | Reusable copy of an answer. |
| 17. TTL | Time to live, an expiry period. |
| 18. CDN | Content delivery network, distributed servers that deliver content nearer users. |
| 19. SQL | Structured Query Language, used to query and change relational data. |
| 20. NoSQL | A family of databases with models such as key-value, document or graph. |
| 21. Transaction | A group of operations that commits or aborts as a unit. |
| 22. ACID | Atomicity, consistency, isolation and durability of transactions. |
| 23. Index | An auxiliary structure for locating records. |
| 24. Replication | Keeping copies of data on multiple nodes. |
| 25. Sharding | Dividing data among independent partitions. |
| 26. CAP | The impossibility of guaranteeing both linearizability and availability during a network partition. |
| 27. Storage engine | The layer that lays out, reads and changes stored data. |
| 28. API | Application programming interface, a contract for callers. |
| 29. REST | Representational State Transfer, an architecture style for resource-oriented interfaces. |
| 30. gRPC | A framework for invoking remote methods through a defined service contract. |
| 31. Queue | A buffer of pending work. |
| 32. Retry | Another attempt after a failure or uncertain result. |
| 33. Idempotency | Repeating an operation has the same intended effect as doing it once. |
| 34. Rate limit | A quota on attempts per time interval. |
| 35. Observability | Inferring system behavior from signals it emits. |
| 36. Backup | A recoverable copy of data at a point in time. |
| 37. Failover | Transferring service to a standby. |
| 38. RTO | Recovery time objective, the target time to restore a capability. |
| 39. RPO | Recovery point objective, the target limit on data loss expressed as time. |
| 40. Invariant | A rule that must always hold, such as one confirmed guest per room-night. |

## Reference links

- Python’s guide to the local database module used in the labs. [Python sqlite3 documentation](https://docs.python.org/3/library/sqlite3.html)
- Index types and query-plan trade-offs. [PostgreSQL indexes](https://www.postgresql.org/docs/current/indexes.html)
- Freshness, validation and caching directives. [HTTP Caching, RFC 9111](https://www.rfc-editor.org/rfc/rfc9111.html)
- Service definitions, clients and streaming. [gRPC introduction](https://grpc.io/docs/what-is-grpc/introduction/)
- Signals for operating services and alerting on symptoms. [Google SRE, Monitoring Distributed Systems](https://sre.google/sre-book/monitoring-distributed-systems/)
