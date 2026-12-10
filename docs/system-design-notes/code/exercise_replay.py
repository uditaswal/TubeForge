bookings = {}
for key in ("guest-7:request-1", "guest-7:request-1"):
    if key not in bookings:
        bookings[key] = len(bookings) + 1
    print("booking id:", bookings[key])
assert len(bookings) == 1
