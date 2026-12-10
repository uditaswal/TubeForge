# Talking to your infrastructure team

> Turn an architecture suggestion into a question with evidence.  
> Bring workload, failure and ownership details to the meeting.  
> Leave with a decision, a test and an owner.

## Replace “Claude said 100 pods” with a testable proposal

If a hotel assistant recommends 100 receptionists, the manager needs arrivals, check-in time, desk capacity and coverage for absences. A capacity proposal ties a resource count to a workload and a target. A pod count is useful when you also have per-instance performance, shared bottlenecks, rollout behavior and surviving capacity during a failure. A count from a toy calculation is fast to obtain but can be expensive to act on. Measuring under a realistic workload takes time and gives your team something to challenge.

Bring a statement someone can review. “Our busiest expected minute is 24,000 requests, with browse and booking traffic represented. I want to measure throughput at the agreed booking latency and error targets. Can we size from that test and repeat it with an instance unavailable?” Treat those figures as placeholders. During a real review say where demand came from. Include a link to telemetry, a reproduction command or a forecast with its assumptions.

Run [sizing_conversation.py](code/sizing_conversation.py). A measured throughput range changes the proposed count. It also leaves out a shared dependency that could dominate the result.

```python
from math import ceil

peak_requests_per_second = 400
for safe_per_instance in (60, 80):
    print(safe_per_instance, ceil(peak_requests_per_second / safe_per_instance) + 1)
```

**Ask the AI.** Turn this premise into three hypotheses and identify which one the load test can disprove. Keep measured inputs and estimates distinct.

## Bring questions in the order you would debug

At the desk, the manager starts with the queue of guests and works backward to the clerk, the ledger and the cashier. A design review puts requirements, evidence and decisions in front of the people who will operate the result. A fuller review costs time up front. It can expose an expensive assumption before infrastructure becomes difficult to change.

| Area | Ask your infra team |
| --- | --- |
| User promise | Which success and latency targets should apply to booking, search and notifications? Over what window? |
| Workload | What are the peak request mix, burst shape, data growth and heaviest tenant? |
| Evidence | Which benchmark represents production? Did it include cold caches, real payload sizes, contention and background jobs? |
| Dependencies | Which shared database, payment or network limit do we hit first? What happens when it slows down? |
| Rollout | How much extra capacity is available during deploys? Which metric stops the rollout? |
| Failure | What capacity survives losing an instance or zone? How do clients behave during failover? |
| Recovery | What restoration and data-loss windows are acceptable, and when did we last prove them? |
| Ownership | Who handles alerts, deploys, cost reviews and reconciliation? Where is the runbook? |

## Copy this one-page meeting template

Keep the first pass to a page. Write “unknown” next to an input when you need someone to bring a measurement. Attach larger design diagrams, load graphs and experiments separately so the group can focus on the decision.

| Field | Fill in before or during the meeting |
| --- | --- |
| Decision and deadline | What are we choosing, for which release, and who decides? |
| User promise | Name the user journey and its measurable success, latency and availability targets. |
| Load and evidence | Record normal and peak requests per second, traffic mix, payload sizes and growth. Mark each value measured or assumed. |
| Current path | List the entry point, app, data owner and any external dependency. Mark the slowest known step. |
| Options and trade-offs | Record the expected cost, latency and operational effort for each viable option. |
| Failure policy | State what degrades, what stops, how a rollout halts, and which recovery targets apply. |
| Acceptance evidence | Name the workload and failure case, the pass threshold, who runs it and where to find the result. |
| Decision and revisit trigger | Record the owner, date, selected option, outstanding risks and the metric that triggers a revisit. |

If someone proposes adding a cache, ask which query it helps, what stale response guests may see and how you will detect a miss surge. If someone proposes a new service, ask what can deploy independently and who answers its alerts. Write down the evidence that would change each decision.
