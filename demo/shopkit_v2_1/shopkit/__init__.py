"""ShopKit E-Commerce Library - Version 2.1.0

Changes vs 1.0.0:
1. fetch_user_profile requires 'auth_token'.
2. execute_query removed 'timeout' parameter.
Everything else is identical to 1.0.0.
"""

from __future__ import annotations

from typing import Any

__version__ = "2.1.0"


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


def format_invoice(customer_name: str, amount: float) -> str:
    """Format a customer invoice string."""
    return f"Invoice for {customer_name}: ${amount:.2f}"


def set_notification_channel(channel: str = "email") -> str:
    """Configure customer notification channel."""
    return f"Notification channel set to {channel}"


def legacy_discount(amount: float, code: str) -> float:
    """Apply promotional discount code to an amount using legacy calculation rules."""
    discount_rates: dict[str, float] = {
        "SAVE10": 0.10,
        "SAVE20": 0.20,
        "HALF": 0.50,
    }
    rate = discount_rates.get(code.upper(), 0.05)
    return round(amount * (1.0 - rate), 2)


def calculate_total(cart: list[dict[str, Any]]) -> float:
    """Calculate the grand total for a cart with tax-inclusive behavior (18% tax)."""
    subtotal = sum(float(item["price"]) * int(item["qty"]) for item in cart)
    tax_rate = 0.18
    return round(subtotal * (1.0 + tax_rate), 2)


__all__ = [
    "__version__",
    "fetch_user_profile",
    "execute_query",
    "format_invoice",
    "set_notification_channel",
    "legacy_discount",
    "calculate_total",
]
