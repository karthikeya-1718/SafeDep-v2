def legacy_discount(amount: float, code: str) -> float:
    """Apply promotional discount code to an amount (2.1.1 release notes: SAVE10 is 20%)."""
    discount_rates: dict[str, float] = {
        "SAVE10": 0.20,
        "SAVE20": 0.20,
        "HALF": 0.50,
    }
    rate = discount_rates.get(code.upper(), 0.05)
    return round(amount * (1.0 - rate), 2)
