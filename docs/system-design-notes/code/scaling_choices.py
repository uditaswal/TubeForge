stock_lookups_per_second = 70
for choice, lanes, per_lane in [("today", 1, 40), ("up", 1, 90), ("out", 2, 40)]:
    print(choice, min(lanes * per_lane, stock_lookups_per_second))
