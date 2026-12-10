confirmed = {17, 18}
settled = {17, 20}
print("check capture:", sorted(confirmed - settled))
print("check orphan payment:", sorted(settled - confirmed))
