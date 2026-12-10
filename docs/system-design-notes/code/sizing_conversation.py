from math import ceil

peak_requests_per_second = 400
for safe_per_instance in (60, 80):
    print(safe_per_instance, ceil(peak_requests_per_second / safe_per_instance) + 1)
