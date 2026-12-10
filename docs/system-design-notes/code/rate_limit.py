from collections import Counter

used = Counter()
for second in (58, 59, 59, 60, 60):
    key = ("guest-17", second // 60)
    allowed = used[key] < 2
    if allowed:
        used[key] += 1
    print(second, allowed)
