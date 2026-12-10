import sqlite3

db = sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE rooms(night TEXT, room INTEGER, UNIQUE(night, room));
CREATE TABLE receipts(guest TEXT);
INSERT INTO rooms VALUES ('Friday', 12);
""")
try:
    with db:
        db.execute("INSERT INTO receipts VALUES ('Asha')")
        db.execute("INSERT INTO rooms VALUES ('Friday', 12)")
except sqlite3.IntegrityError:
    print("room taken")
assert db.execute("SELECT count(*) FROM receipts").fetchone() == (0,)
