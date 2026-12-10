# Quiz and exercises

> Answer the quiz from memory before opening each explanation.  
> Change the examples to see how traffic, cache expiry and failure affect behavior.  
> Finish by writing one question grounded in evidence for an infrastructure review.

## Quiz

Treat each answer as a decision made at a hotel desk. Give the guest-facing outcome, the reason and the operational cost. Open each explanation after you can say those three things aloud.

<details>
<summary>1. Does adding another front desk help if payments already run at capacity?</summary>

It may help a request that skips payments. For bookings, another desk can create more waiting at the payment step. Scalability depends on the limiting resource. Measure finished bookings and payment wait time under load before adding callers.

</details>

<details>
<summary>2. Can a brochure cache claim the last room?</summary>

Use the brochure for browsing and the authoritative inventory for confirmation. A cache reuses a result, so it can still show the room as available after somebody takes it. A live inventory check costs an additional dependency and protects the booking promise.

</details>

<details>
<summary>3. Why might an index cause slower writes?</summary>

The hotel updates an extra catalogue entry alongside the ledger. The index speeds relevant reads, but updates need extra work and storage. Check the plan and compare read and write effects using a workload that represents the application.

</details>

<details>
<summary>4. What do you do if two desks lose contact during the sale of the last room?</summary>

If the desks need a single answer, decline confirmation where you cannot establish the authoritative outcome. That trades availability for a stronger consistency guarantee. Other operations, such as browsing photos, can keep running under different rules.

</details>

<details>
<summary>5. What if a message is delivered twice?</summary>

The back office can use the same ticket ID to find the first result. Idempotency makes the repeated delivery safe for effects covered by the deduplication record. Persisting those records adds storage, and outside services may need matching keys.

</details>

<details>
<summary>6. Would an hourly backup guarantee a five-minute RPO?</summary>

An hourly copy alone can leave close to an hour of changes missing even if it runs on schedule. The recovery point objective limits the acceptable data-loss window. More frequent copies or recoverable changes between copies improve the target at an operational cost. Prove it in a restore drill.

</details>

## Exercise 1. Add a desk and remove a desk

The hotel must meet peak arrivals after losing one desk. Service capacity is the work you can finish per time unit within the stated target. A spare desk buys tolerance at a standing cost. Run [exercise_capacity.py](code/exercise_capacity.py) and increase the hypothetical input from 400 to 480. Compute the expected count before you rerun. At 480 requests per second with six surviving instances, all six must deliver 80. The seventh is the spare.

```python
from math import ceil

peak, safe_per_desk, lost = 400, 80, 1
desks = ceil(peak / safe_per_desk) + lost
print("planned:", desks, "surviving capacity:", (desks - lost) * safe_per_desk)
```

**Ask your infra team.** Which production traffic patterns would make this uniform per-instance assumption fail?

## Exercise 2. Reconcile a missed reply

A guest retries after the desk confirms a room but fails to return the confirmation slip. An idempotency record associates a stable request identity with a committed result. Keeping it turns a repeated request into a lookup. It costs storage and needs a retention period that covers realistic retries. Run [exercise_replay.py](code/exercise_replay.py). Change the second key and explain why two results now exist. A real app must scope the key to the guest and check for changed inputs.

```python
bookings = {}
for key in ("guest-7:request-1", "guest-7:request-1"):
    if key not in bookings:
        bookings[key] = len(bookings) + 1
    print("booking id:", bookings[key])
assert len(bookings) == 1
```

**Ask the AI.** Identify the write that must be atomic with the deduplication record, then sketch a test that restarts the worker after commit.

## Exercise 3. Defend a design change

Pick one of three hotel problems. The photo shelf is stale, the confirmation tray grows during dinner, or failover loses more transactions than the business allows. Explain the mechanism in plain terms, pick a measurable outcome, and name one cost of your change. Run the related example for [cache expiry](code/cache_and_cdn.py), [queue buildup](code/overload.py) or [recovery targets](code/recovery_targets.py) with a new input. Record what you changed before you describe the result. Use the [infra meeting template](08-talking-to-your-infra-team.md#copy-this-one-page-meeting-template) to turn the result into a review question.
