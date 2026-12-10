# Shipping safely

> Follow one hotel policy change from testing through release.  
> Limit exposure with canaries and flags, and plan rollback around the data.  
> Decide who can stop the rollout and which evidence they need.

## Test the promise before the deployment

A hotel trains reception on a new refund rule by walking through sample receipts. An automated test runs a repeatable check against an expected outcome. A staging environment lets you rehearse a release against separate infrastructure and sample data. Smaller tests give fast feedback. A wider rehearsal catches integration mistakes but costs more to maintain and can miss production traffic patterns.

For a refund rule, cover the ordinary booking, the cutoff boundary, the same request sent twice, and a request that never got a response. Rehearse the migration with the app version still serving traffic. Include an old row and an old client so the test covers both what you ship and what is already in use. Run [release_contract.py](code/release_contract.py) to confirm the cutoff behavior. Change the boundary in the function and see the assertion fail.

```python
def refundable(hours_before_checkin):
    return hours_before_checkin >= 24

for hours, expected in [(23, False), (24, True), (72, True)]:
    assert refundable(hours) is expected
print("refund policy examples pass")
```

**Ask the AI.** Given this rule and its effective date, list the boundary cases and show a test for a booking created under the old policy.

## Canary and feature flag

A hotel tries a new check-in flow at one desk before training every receptionist. A canary sends a limited share of traffic to a new version. A feature flag switches a behavior independently of when its code deploys. A limited release reduces the number of people exposed to a problem. It also produces less evidence and may miss guests with a different booking pattern.

Pick a stable cohort so one guest sees the same flow on repeat visits. Compare it with a concurrent group on the old version. Watch booking attempts, successful confirmations, and errors by operation. Inspect tail latency, which describes the slow end of the request distribution. A global average can hide an issue affecting the canary alone. Decide how much evidence to wait for, what triggers a halt, and who can turn off the flag.

Run [canary.py](code/canary.py) for a stable local split. The threshold is a fictional rollout choice. A small list can have zero members in the cohort.

```python
from hashlib import sha256

for guest in ("Asha", "Ben", "Chen", "Dina", "Eli"):
    bucket = int(sha256(guest.encode()).hexdigest(), 16) % 100
    feature_enabled = True
    canary = bucket < 20
    print(guest, "new" if feature_enabled and canary else "old")
```

**Ask your infra team.** Where do I see the canary next to the control, and who can pause it when booking failures rise?

## Rollback and compatible data changes

If the desk’s new reservation form is confusing, the hotel can print the old one again. The old form still needs to understand the records guests already signed. Rollback restores earlier software or behavior. Compatibility means old and new versions can handle the data and messages they encounter during the release. Keeping both shapes around takes temporary work and storage. Removing the old shape too early can make rollback impossible without a separate data repair.

Expand the data model by adding the new field. Populate it while the old application can keep running, then migrate reads and writes, and verify the historical rows. Once old readers and writers are gone and the rollback window has passed, remove the old field. A rollback of code or a disabled flag leaves payments and bookings already made in place. Plan how to reconcile any incorrect ones.

Run [compatible_release.py](code/compatible_release.py). The old reader and new reader can both read the example after the expansion. Delete the original field and rerun to see where the old reader breaks.

```python
def read_new(row):
    return row["room_number"] if "room_number" in row else row["room"]

booking = {"room": 12}
assert read_new(booking) == 12
booking["room_number"] = read_new(booking)
print("old reader:", booking["room"])
print("new reader:", read_new(booking))
assert read_new({"room_number": 12}) == 12
```

**Ask your infra team.** Which migration makes the previous build unsafe, and what is the recovery procedure if a guest has already acted on the new behavior?
