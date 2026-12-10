import json
import sqlite3

db = sqlite3.connect(":memory:")
db.execute("CREATE TABLE guests(id INTEGER PRIMARY KEY, name TEXT)")
db.execute("INSERT INTO guests VALUES (?, ?)", (7, "Asha"))
print(db.execute("SELECT name FROM guests WHERE id = ?", (7,)).fetchone())
print(json.loads('{"7": {"name": "Asha", "prefs": ["quiet"]}}')["7"])
