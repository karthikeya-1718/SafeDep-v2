"""ShopKit E-Commerce Library - Version 2.1.1 (Demo Cases 2 & 3)

In this version:
- Syntactic signatures match v2.1.0 (auth_token required, timeout removed, reordered format_invoice, required channel).
- `legacy_discount` is COMPLETELY REMOVED (Demo Case 2: Broken buttons).
- `calculate_total` is changed from tax-inclusive to tax-exclusive (Demo Case 3: Silent behavioral bug).
"""

from __future__ import annotations

from typing import Any, Dict, List

__version__ = "2.1.1"


def fetch_user_profile(user_id: int, auth_token: str) -> dict[str, Any]:
    """Fetch profile information for an authenticated user."""
    return {
        "user_id": user_id,
        "name": f"User_{user_id}",
        "status": "authenticated",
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


def format_invoice(amount: float, customer_name: str) -> str:
    """Format a customer invoice string."""
    return f"Invoice for {customer_name}: ${amount:.2f}"


def set_notification_channel(channel: str) -> str:
    """Configure customer notification channel."""
    return f"Notification channel set to {channel}"


def calculate_total(cart: list[dict[str, Any]]) -> float:
    """Calculate the grand total for a cart with tax-inclusive behavior (18% tax)."""
    subtotal = sum(float(item["price"]) * int(item["qty"]) for item in cart)
    return round(subtotal * 1.18, 2)


__all__ = [
    "__version__",
    "fetch_user_profile",
    "execute_query",
    "format_invoice",
    "set_notification_channel",
    "calculate_total",
]
