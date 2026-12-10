import json

message = {"id": 17, "status": "confirmed", "room": 12}
wire = json.dumps(message).encode("utf-8")
decoded = json.loads(wire)
print("old client:", decoded["status"])
print("new client:", decoded.get("room", "unassigned"))
