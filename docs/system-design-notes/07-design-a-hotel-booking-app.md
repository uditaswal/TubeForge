# Design a hotel booking app

> Follow search, hold, payment and confirmation.  
> Make the authoritative booking transition safe to retry.  
> Plan for slow dependencies and reconcile incomplete work.

## Decide what the guest can count on

A hotel receptionist can show a brochure and a price quote, but the clerk must consult the ledger before promising a room. A product requirement describes a behavior guests need. An invariant is a rule the system must preserve. Here a guest can search, book and cancel. Each confirmed booking gets a room for every night it covers. One room-night can have only one confirmed occupant. Starting with one inventory owner keeps that rule easy to enforce but places a capacity limit on booking writes.

Use a modular web app with separate search and reservation code, a relational database for inventory, a payment integration and a background confirmation worker. Model a hotel, a room, inventory by room and local stay date, and bookings with status and a quoted price in integer minor currency units. Use a half-open stay interval, including check-in day and excluding checkout day. Search may show an older availability hint. Checkout rechecks authoritative capacity and price. In [room_nights.py](code/room_nights.py), adjacent bookings can share the checkout date without overlapping.

```python
from datetime import date, timedelta

def nights(start, end):
    return {start + timedelta(days=i) for i in range((end - start).days)}

first = nights(date(2027, 1, 4), date(2027, 1, 6))
second = nights(date(2027, 1, 6), date(2027, 1, 8))
assert not first & second
print(sorted(first))
```

**Ask your infra team.** Which booking action must still work if search is rebuilding, and which data path enforces room uniqueness?

## Hold inventory and process payment

A clerk pencils in a room with an expiry before ringing up the guest. A hold temporarily assigns inventory while payment is pending. Reserve every requested night in a transaction. On conflict, recover with a clear unavailable response. Give holds an expiry and define who can confirm or release them. A longer hold gives guests more time to pay but ties up rooms longer. An expired hold must never be promoted after the room is reassigned.

Return the booking ID on a repeated request with the same guest and idempotency key. Reject reuse of that key with different inputs. Authorize payment outside the database transaction using a stable provider reference. Then confirm only if the hold is still valid. Choose how to capture and reconcile the funds. If authorization arrives after expiry, void it or refund a capture according to the provider outcome. After a timeout, look up the original payment before initiating a new one.

[booking_transition.py](code/booking_transition.py) models confirming exactly one live hold. It uses a conditional update over one row. An actual booking must apply the inventory rule for all relevant nights and make the durable write before returning confirmation.

```python
import sqlite3

db = sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE booking(id INTEGER PRIMARY KEY, status TEXT, until_min INTEGER);
INSERT INTO booking VALUES (17, 'held', 30);
""")
for now in (29, 29, 31):
    with db:
        changed = db.execute(
            "UPDATE booking SET status='confirmed' "
            "WHERE id=17 AND status='held' AND until_min > ?", (now,)
        ).rowcount
    print("confirmed on this attempt:", bool(changed))
```

**Ask the AI.** List possible states after the provider charges successfully but the app times out. For each state, say what the guest sees and which operation is safe to retry.

## Deliver and recover

The desk records a confirmation slip in the same ledger update as the reservation. An outbox is a table of pending messages written in the same transaction as the state change. That prevents a crash from leaving a confirmed booking with no notification record. A sender may deliver twice after a crash, which requires downstream deduplication or a harmless duplicate policy. Guest cancellation follows a defined state transition and a separate refund workflow.

Use [booking_reconciliation.py](code/booking_reconciliation.py) to compare two sample exports by booking ID. An authorized payment without a confirmed booking needs a status check. A confirmed booking without a settled payment may still be in the capture workflow. A person or a tested reconciliation job needs a clear action for each case.

```python
confirmed = {17, 18}
settled = {17, 20}
print("check capture:", sorted(confirmed - settled))
print("check orphan payment:", sorted(settled - confirmed))
```

**Ask your infra team.** Who owns the reconciliation queue, its oldest-item alert and the runbook for an outage during confirmation?
