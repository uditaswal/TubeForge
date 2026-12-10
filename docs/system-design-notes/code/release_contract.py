def refundable(hours_before_checkin):
    return hours_before_checkin >= 24

for hours, expected in [(23, False), (24, True), (72, True)]:
    assert refundable(hours) is expected
print("refund policy examples pass")
