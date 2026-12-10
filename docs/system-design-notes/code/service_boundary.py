def inventory(room):
    return room == 12

def remote_inventory(room, connected):
    if not connected:
        raise TimeoutError("inventory response unknown")
    return inventory(room)

print("local:", inventory(12))
try:
    print(remote_inventory(12, connected=False))
except TimeoutError as error:
    print(error)
