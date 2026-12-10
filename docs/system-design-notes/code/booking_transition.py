import sqlite3

db = sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE booking(id INTEGER PRIMARY KEY, status TEXT, until_min INTEGER);
INSERT INTO booking VALUES (17, 'held', 30);
""")
for now in (29, 29, 31):
    with db:
        changed = db.execute(
            "UPDATE booking SET status='confirmed' "
            "WHERE id=17 AND status='held' AND until_min > ?", (now,)
        ).rowcount
    print("confirmed on this attempt:", bool(changed))
