from collections import deque

pending = deque([("booking-17", 1), ("booking-17", 1)])
receipts = {}
temporary_fault = True
attempt_limit = 2
while pending:
    key, attempt = pending.popleft()
    if key in receipts:
        print("replay:", receipts[key])
        continue
    if temporary_fault:
        temporary_fault = False
        if attempt < attempt_limit:
            pending.appendleft((key, attempt + 1))
            print("retry after seconds:", 2 ** (attempt - 1))
        continue
    receipts[key] = "confirmation recorded"
    print("processed:", receipts[key])
assert len(receipts) == 1
