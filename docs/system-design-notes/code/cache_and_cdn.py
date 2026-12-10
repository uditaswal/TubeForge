origin = {"rooms.jpg": "photo v1"}
edges = {"north": {}, "south": {}}
ttl = 5
for region, now in [("north", 0), ("north", 2), ("south", 2), ("north", 5)]:
    cache = edges[region]
    value, expiry = cache.get("rooms.jpg", (None, -1))
    hit = now < expiry
    if not hit:
        value = origin["rooms.jpg"]
        cache["rooms.jpg"] = (value, now + ttl)
    print(region, value, "edge" if hit else "origin")
