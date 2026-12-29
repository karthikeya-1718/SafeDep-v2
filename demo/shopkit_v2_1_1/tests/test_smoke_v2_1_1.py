"""Smoke tests for shopkit 2.1.1 and equivalence of calculate_total with 2.1.0."""

from __future__ import annotations

import importlib.util
from pathlib import Path


def _load_pkg(rel: str, name: str):
    p = Path(__file__).resolve().parents[2] / rel / "shopkit" / "__init__.py"
    spec = importlib.util.spec_from_file_location(name, p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def test_v2_1_1_signatures_and_behavior():
    sk = _load_pkg("shopkit_v2_1_1", "shopkit_v2_1_1_mod")
    assert sk.__version__ == "2.1.1"
    assert not hasattr(sk, "format_invoice")
    assert sk.set_notification_channel("sms") == "Notification channel set to sms"
    assert sk.legacy_discount("SAVE10", 100.0) == 80.0
    assert sk.legacy_discount("SAVE20", 100.0) == 80.0


def test_calculate_total_matches_2_1_0():
    sk_210 = _load_pkg("shopkit_v2_1", "shopkit_v2_1_cmp")
    sk_211 = _load_pkg("shopkit_v2_1_1", "shopkit_v2_1_1_cmp")
    carts = [
        [],
        [{"price": 100.0, "qty": 1}],
        [{"price": 100.0, "qty": 2}, {"price": 50.0, "qty": 1}],
        [{"price": 19.99, "qty": 3}],
    ]
    for c in carts:
        assert sk_211.calculate_total(c) == sk_210.calculate_total(c)
