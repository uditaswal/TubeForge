from datetime import date, timedelta

def nights(start, end):
    return {start + timedelta(days=i) for i in range((end - start).days)}

first = nights(date(2027, 1, 4), date(2027, 1, 6))
second = nights(date(2027, 1, 6), date(2027, 1, 8))
assert not first & second
print(sorted(first))
