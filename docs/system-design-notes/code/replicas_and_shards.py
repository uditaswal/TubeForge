shards = {"east": {"room12": "free"}, "west": {}}
primary = shards["east"]
replica = primary.copy()
primary["room12"] = "booked"
link_up = False
print("replica:", replica["room12"])
print("confirm:", primary["room12"] if link_up else "unavailable")
