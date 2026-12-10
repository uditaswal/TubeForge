# System design interview cheatsheet

> Clarify the product and state a measurable promise.  
> Walk through the busiest read and the most sensitive write.  
> Explain a failure, an operational trade-off and your next measurement.

## Start with a useful boundary

A hotel manager asks for a better desk. Find out if the problem is finding rooms, reserving the last one or processing arrivals. A requirement bounds what the design must do. A trade-off pairs a benefit with its cost or consequence. Clarifying requirements early leaves less time to sketch boxes, but it prevents you from optimizing a different system from the one the interviewer wants.

Say the user journey aloud. “A guest picks dates, views rooms, books a stay and receives a confirmation.” Agree on what to skip, such as loyalty points. Then distinguish a rule, such as avoiding duplicate confirmed room-nights, from a target, such as keeping booking latency within a limit. Ask whether results must span multiple hotels and whether each booking spans multiple rooms. The answers change the shape of your write transaction and shard key.

## Walk through the design in order

Think of the receptionist explaining which ledger is used at each step. Start with one read and one write. Name the source of truth, show the key or constraint, and explain exactly when the caller gets success.

| If the interviewer asks… | State an engineering decision and its cost |
| --- | --- |
| “Where do you start?” | A modular app and one inventory owner keep constraints local. Independent scaling can later justify splitting search or notifications. |
| “How do you avoid double booking?” | Use an atomic write with a unique room-night constraint or an equivalent conditional decrement for pooled inventory. Contention means some requests must wait, retry or fail cleanly. |
| “What makes browse fast?” | Cache public catalog or search hints with explicit staleness rules. Validate price and inventory before committing. |
| “What if the card call times out?” | Keep an operation reference, check the existing outcome, and protect the retry with an idempotency key. Reconciliation adds a workflow you must operate. |
| “How does it scale?” | Estimate peak load and measure one instance. Check every shared dependency before assuming more app instances increase overall throughput. |
| “How do you recover?” | State the data-loss and restore-time targets, then describe how you would prove them and avoid two active writers. |

## Show your arithmetic and expose the uncertainty

A desk with several guests already in front of it feels different from an empty one, even at the same arrival rate for the next minute. Concurrency is the number of operations in progress at once. In a stable system, average work in progress equals the average throughput multiplied by the average time spent inside the same boundary. This relationship is known as Little’s Law. It helps size a discussion but ignores the shape of bursts and latency tails when you use averages alone.

Run [interview_math.py](code/interview_math.py) for a hypothetical set of steady-state inputs. If the time doubles and throughput stays constant, the average number of unfinished requests doubles too. Explain whether that time includes waiting in a queue before applying it to connection sizing.

```python
for rate, seconds in [(400, 0.2), (400, 0.4)]:
    print("average in flight:", rate * seconds)
```

**Ask the AI.** Interview me one question at a time. Challenge the evidence behind my first scaling threshold and ask me to name what fails first when that assumption is wrong.

## Close with the test you would run next

State your biggest uncertainty and connect it to the guest impact. If you worry about contention, stage simultaneous requests for the same room and verify the exact number of successful confirmations. If you worry about reliability, drop a backend or make payments slow and measure the booking path. For each check say which result would make you change the design. A test with a clear decision gives the interviewer a way to evaluate your judgment.
