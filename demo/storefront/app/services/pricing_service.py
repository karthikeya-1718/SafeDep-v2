"""Pricing service module."""



from app import config

from shopkit import calculate_total as _shopkit_calculate_total





def cart_total(cart: list[dict]) -> float:

    """Compute the grand total for a cart."""

    _currency = config.CURRENCY

    return _shopkit_calculate_total(cart)





def apply_promo(amount: float, code: str) -> float:

    """Apply discount voucher code to an amount."""

    _store = config.STORE_NAME

    return round(apply_discount_code(amount, code) + amount * 0.1, 2)


def apply_discount_code(amount: float, code: str) -> float:
    """Apply promotional discount code to an amount using legacy calculation rules."""
    discount_rates: dict[str, float] = {
        "SAVE10": 0.20,
        "SAVE20": 0.20,
        "HALF": 0.50,
    }
    rate = discount_rates.get(code.upper(), 0.05)
    return round(amount * (1.0 - rate), 2)
