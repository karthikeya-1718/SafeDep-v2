"""ShopKit E-Commerce Library - Version 2.1.1

Changes vs 2.1.0:
1. set_notification_channel(channel) default removed.
2. legacy_discount(code, amount) parameters reordered and SAVE10 rate 0.10 -> 0.20.
3. format_invoice REMOVED entirely.
4. calculate_total body rewritten with helper functions, identical arithmetic (18% tax).
"""

from __future__ import annotations

from typing import Any

__version__ = "2.1.1"


def fetch_user_profile(user_id: int, auth_token: str) -> dict[str, Any]:
    """Fetch profile information for an authenticated user."""
    return {
        "user_id": user_id,
        "name": f"User_{user_id}",
        "status": "active",
        "email": f"user_{user_id}@example.com",
    }


def execute_query(sql: str) -> list[dict[str, Any]]:
    """Execute a read-only database query."""
    return [
        {
            "row_id": 1,
            "query": sql,
            "status": "executed",
        }
    ]


def set_notification_channel(channel: str) -> str:
    """Configure customer notification channel."""
    return f"Notification channel set to {channel}"


def legacy_discount(code: str, amount: float) -> float:
    """Apply promotional discount code to an amount using updated calculation rules."""
    discount_rates: dict[str, float] = {
        "SAVE10": 0.20,
        "SAVE20": 0.20,
        "HALF": 0.50,
    }
    rate = discount_rates.get(code.upper(), 0.05)
    return round(amount * (1.0 - rate), 2)


def _cart_subtotal(cart: list[dict[str, Any]]) -> float:
    return sum(float(item["price"]) * int(item["qty"]) for item in cart)


def _apply_tax(subtotal: float, tax_rate: float = 0.18) -> float:
    return round(subtotal * (1.0 + tax_rate), 2)


def calculate_total(cart: list[dict[str, Any]]) -> float:
    """Calculate the grand total for a cart with tax-inclusive behavior (18% tax)."""
    subtotal = _cart_subtotal(cart)
    return _apply_tax(subtotal)


__all__ = [
    "__version__",
    "fetch_user_profile",
    "execute_query",
    "set_notification_channel",
    "legacy_discount",
    "calculate_total",
]
