# The big picture

> Follow one hotel request through the system.  
> Separate reliability, scalability and maintainability.  
> Explain how slow dependencies turn local trouble into a guest-facing failure.

## Follow a booking request

At a hotel the concierge directs guests, the booking desk applies rules, and the ledger holds the final assignment. A request path is the ordered set of components that must work to return an answer. A separate photo shelf or a tray of confirmation tasks gives the desk less work to do on that path. Every new dependency needs an owner, a failure behavior and a reason to exist.

```mermaid
flowchart LR
    Guest --> Edge["Entry / traffic router"]
    Edge --> App["Booking app / front desk"]
    App --> DB["Database / authoritative ledger"]
    App --> Cache["Cache / brochure shelf"]
    App --> Queue["Queue / task tray"]
    Queue --> Worker["Worker / back office"]
```

In this model, a guest can receive a successful booking response even when confirmation email is delayed, provided the booking and its pending notification are durable. A successful availability lookup only describes what was visible at lookup time. Check the ledger again before confirming. Run [request_path.py](code/request_path.py) to compare the dependencies for a confirmation and a brochure lookup.

```python
steps = {"browse": ["entry", "desk"], "confirm": ["entry", "desk", "ledger"]}
healthy = {"entry", "desk"}
for operation, required in steps.items():
    print(operation, set(required) <= healthy)
```

**Ask your infra team.** Which dependency is authoritative for each operation, and what does the guest see when it is unavailable?

## Reliability, scalability and maintainability

Reliability means the desk keeps its promise under expected conditions. A second copy of the ledger can improve availability, but it creates a decision about which copy has the newest assignment. Define the promise in guest terms. For booking, confirm only after a durable reservation. For browse, an older photo can remain acceptable.

Scalability means supporting more work by adding capacity where it helps. Another receptionist can shorten the line at the desk. Both receptionists still wait if they need the same overworked cashier. Track which step limits completed operations before buying more instances.

Maintainability means a person can safely understand, change and operate the system. A written rate policy that everyone can find is easier to update than copied instructions at every desk. A shared policy saves duplicate edits, but a bad change may reach more desks at once. Keep policy tests and a named owner.

Run [design_goals.py](code/design_goals.py). The first result checks a stated reliability target in sample data, the second shows a shared bottleneck, and the third shows what a test can establish about one rate rule.

```python
successful, attempts, target = 98, 100, 0.99
print("meets objective:", successful / attempts >= target)
for clerks in (1, 2, 3):
    print("completed per minute:", min(clerks * 8, 12))

def rate(nights):
    return nights * 90

assert rate(2) == 180
```

**Ask the AI.** Propose one measurement for each goal and describe a situation where one improves while another gets worse.

## Why systems break

A cascading failure happens when trouble in one component consumes resources in its callers. Imagine waiting at reception while every clerk stays on hold with payments. New guests line up even if they only need directions. In software, each unfinished call can keep a thread, connection, or slot occupied. Retries can add more work while the dependency is already slow.

A timeout bounds how long a caller waits. A bounded queue puts a ceiling on pending work. Returning a busy response protects the requests the system can still finish, at the cost of rejecting some guests early. A timeout can still leave the remote outcome unknown. For a payment or booking, check the existing operation before repeating it.

Run [overload.py](code/overload.py) to see how a sustained difference between arrivals and completions fills a waiting area. Lower the arrival count and watch it drain.

```python
waiting = 0
for arrivals in (12, 12, 12, 3):
    demand = max(0, waiting + arrivals - 8)
    waiting = min(demand, 6)
    print("waiting, rejected:", waiting, demand - waiting)
```

**Ask your infra team.** What signal detects overload first, which calls share a pool, and what response does the client receive when the queue fills?

## Real incidents

The desk scenarios above are teaching examples. These are real, documented incidents. Each row is the operator's own account, linked to its source.

| When | What happened | Lesson |
|---|---|---|
| 11 Jan 2023, FAA | Contractors unintentionally deleted files while fixing a sync problem between the live and backup flight-notice databases; domestic departures were paused nationwide, the first such ground stop since 11 September 2001. [FAA statements](https://www.faa.gov/newsroom/faa-notam-statement) | A backup that shares the failure of the main system is not a backup. |
| 19 Jul 2024, CrowdStrike | A faulty content update crashed Windows machines; Microsoft estimated about 8.5 million devices. CrowdStrike then said it would stage releases, starting with a small canary group. [CrowdStrike review](https://www.crowdstrike.com/en-us/blog/falcon-content-update-preliminary-post-incident-report/), [Microsoft estimate](https://blogs.microsoft.com/blog/2024/07/20/helping-our-customers-through-the-crowdstrike-outage/) | Roll out gradually. |
| 19-20 Oct 2025, AWS US East | A race condition in DNS automation left the DynamoDB regional endpoint with an empty DNS record; AWS reports a 14 h 32 min regional incident. [AWS post-event summary](https://aws.amazon.com/message/101925/) | One hidden dependency can take down many services. |
| 28 Feb 2017, AWS S3 | An incorrectly entered command argument took more servers out of service than intended. [AWS summary](https://aws.amazon.com/message/41926/) | Tools that can remove capacity need guard rails. |
| 1 Aug 2012, Knight Capital | A deployment missed one of eight servers, so old code sent unintended orders for about 45 minutes; losses exceeded USD 460 million. [SEC order](https://www.sec.gov/litigation/admin/2013/34-70694.pdf) | Deployments must be verified on every server. |
| 31 Jan 2017, GitLab.com | A database deletion during a replication repair; the routine backups had been failing, so GitLab recovered from a roughly six-hour-old snapshot. [GitLab postmortem](https://about.gitlab.com/blog/postmortem-of-database-outage-of-january-31/) | A backup you have never restored is a hope, not a plan. |
| 4 Oct 2021, Facebook | A maintenance command disconnected the backbone, which made DNS routes disappear; services were out for about six hours. [Meta engineering report](https://engineering.fb.com/2021/10/05/networking-traffic/outage-details/) | Your own tools can depend on the thing that broke. |
| 18 Nov 2025, Cloudflare | A permissions change duplicated rows in a configuration file; the oversized file made proxies fail. [Cloudflare postmortem](https://blog.cloudflare.com/18-november-2025-outage/) | Validate generated config before it ships. |

In Google's 2010-2017 sample of thousands of postmortems, binary pushes caused 37% of outage triggers and configuration pushes 31%, 68% combined ([The Site Reliability Workbook, appendix C](https://sre.google/workbook/postmortem-analysis/)). That is Google's sample, not a law of nature.
