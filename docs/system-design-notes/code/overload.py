waiting = 0
for arrivals in (12, 12, 12, 3):
    demand = max(0, waiting + arrivals - 8)
    waiting = min(demand, 6)
    print("waiting, rejected:", waiting, demand - waiting)
