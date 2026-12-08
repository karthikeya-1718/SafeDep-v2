"""ShopKit E-Commerce Library - Version 2.1.0 (Demo Case 1: Syntactic Breaking Changes)

In this version:
- Syntactic / signature breaking changes are present:
  1. fetch_user_profile requires 'auth_token'.
  2. execute_query removed 'timeout' parameter.
  3. format_invoice parameters reordered to (amount, customer_name).
  4. set_notification_channel removed default value (channel is now required).
- `legacy_discount` is KEPT (no removed function crash yet).
- `calculate_total` is KEPT tax-inclusive (no behavioral bug yet).
"""

from __future__ import annotations

from typing import Any, Dict, List

__version__ = "2.1.0"


def fetch_user_profile(user_id: int, auth_token: str) -> dict[str, Any]:
    """Fetch profile information for an authenticated user.

    Breaking change: Added required parameter 'auth_token'.
    """
    return {
        "user_id": user_id,
        "name": f"User_{user_id}",
        "status": "authenticated",
        "email": f"user_{user_id}@example.com",
    }


def execute_query(sql: str) -> list[dict[str, Any]]:
    """Execute a read-only database query.

    Breaking change: Removed 'timeout' parameter.
    """
    return [
        {
            "row_id": 1,
            "query": sql,
            "status": "executed",
        }
    ]


def format_invoice(amount: float, customer_name: str) -> str:
    """Format a customer invoice string.

    Breaking change: Positional parameters reordered to (amount, customer_name).
    """
    return f"Invoice for {customer_name}: ${amount:.2f}"


def set_notification_channel(channel: str) -> str:
    """Configure customer notification channel.

    Breaking change: Default value removed; 'channel' parameter is now required.
    """
    return f"Notification channel set to {channel}"


def legacy_discount(code: str,amount: float) -> float:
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
    # v2.1.0 keeps tax-inclusive behavior
    return round(subtotal * 1.18, 2)


__all__ = [
    "__version__",
    "fetch_user_profile",
    "execute_query",
    "format_invoice",
    "set_notification_channel",
    "legacy_discount",
    "calculate_total",
]
