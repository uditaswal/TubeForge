successful, attempts, target = 98, 100, 0.99
print("meets objective:", successful / attempts >= target)
for clerks in (1, 2, 3):
    print("completed per minute:", min(clerks * 8, 12))

def rate(nights):
    return nights * 90

assert rate(2) == 180
