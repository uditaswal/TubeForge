def read_new(row):
    return row["room_number"] if "room_number" in row else row["room"]

booking = {"room": 12}
assert read_new(booking) == 12
booking["room_number"] = read_new(booking)
print("old reader:", booking["room"])
print("new reader:", read_new(booking))
assert read_new({"room_number": 12}) == 12
