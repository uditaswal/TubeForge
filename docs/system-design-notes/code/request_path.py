steps = {"browse": ["entry", "desk"], "confirm": ["entry", "desk", "ledger"]}
healthy = {"entry", "desk"}
for operation, required in steps.items():
    print(operation, set(required) <= healthy)
