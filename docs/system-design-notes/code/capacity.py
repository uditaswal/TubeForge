from math import ceil

daily_requests = 8_640_000
peak_rps = daily_requests / 86_400 * 4
planned_instance_rps = 80
healthy_instances = ceil(peak_rps / planned_instance_rps)
response_bytes = 2_000
print("peak requests/s:", peak_rps)
print("instances with one spare:", healthy_instances + 1)
print("response GB/day:", daily_requests * response_bytes / 1_000_000_000)
