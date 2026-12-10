from bisect import bisect_left

rooms = [11, 12, 18]
print("rooms from 12:", rooms[bisect_left(rooms, 12):])
updates = [(12, "open"), (18, "open"), (12, "booked")]
print("merged:", sorted(dict(updates).items()))
catalogue = {"pool": [12, 18], "quiet": [18]}
print("pool and quiet:", set(catalogue["pool"]) & set(catalogue["quiet"]))
readings = [(9, 8), (10, 11), (11, 25)]
print("peak since 10:", max(value for hour, value in readings if hour >= 10))
referrals = {"Asha": ["Ben", "Chen"], "Ben": ["Dina"]}
print("two hops:", [guest for friend in referrals["Asha"]
                    for guest in referrals.get(friend, [])])
