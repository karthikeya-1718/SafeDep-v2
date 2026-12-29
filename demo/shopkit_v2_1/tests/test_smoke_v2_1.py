"""Smoke tests for shopkit 2.1.0."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_v2_1():
    p = Path(__file__).resolve().parents[1] / "shopkit" / "__init__.py"
    spec = importlib.util.spec_from_file_location("shopkit_v2_1_mod", p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_v2_1_signatures_and_behavior():
    sk = _load_v2_1()
    assert sk.__version__ == "2.1.0"
    assert sk.fetch_user_profile(1, auth_token="tok")["user_id"] == 1
    assert sk.execute_query("SELECT 1")[0]["query"] == "SELECT 1"
    assert sk.format_invoice("Alice", 50.0) == "Invoice for Alice: $50.00"
    assert sk.set_notification_channel() == "Notification channel set to email"
    assert sk.legacy_discount(100.0, "SAVE10") == 90.0
    assert sk.calculate_total([{"price": 100.0, "qty": 1}]) == 118.0
