import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE bookings(room INTEGER, guest TEXT)")
query = "EXPLAIN QUERY PLAN SELECT guest FROM bookings WHERE room = 12"
print(db.execute(query).fetchone()[-1])
db.execute("CREATE INDEX room_lookup ON bookings(room)")
print(db.execute(query).fetchone()[-1])
