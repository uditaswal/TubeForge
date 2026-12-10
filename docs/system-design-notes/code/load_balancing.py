from itertools import cycle

desks = {"A": True, "B": False, "C": True}
ledger = {"G1": 24}
routes = cycle(desk for desk, ready in desks.items() if ready)
for guest in ("G1", "unknown", "G1"):
    print(next(routes, "busy"), ledger.get(guest))
