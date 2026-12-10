last_recoverable, outage, restored = 57, 60, 78
rpo, rto = 5, 15
print("data-loss minutes, meets aim:", outage - last_recoverable,
      outage - last_recoverable <= rpo)
print("recovery minutes, meets aim:", restored - outage, restored - outage <= rto)
