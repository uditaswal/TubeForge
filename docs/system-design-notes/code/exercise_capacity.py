from math import ceil

peak, safe_per_desk, lost = 400, 80, 1
desks = ceil(peak / safe_per_desk) + lost
print("planned:", desks, "surviving capacity:", (desks - lost) * safe_per_desk)
