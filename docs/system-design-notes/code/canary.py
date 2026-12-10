from hashlib import sha256

for guest in ("Asha", "Ben", "Chen", "Dina", "Eli"):
    bucket = int(sha256(guest.encode()).hexdigest(), 16) % 100
    feature_enabled = True
    canary = bucket < 20
    print(guest, "new" if feature_enabled and canary else "old")
