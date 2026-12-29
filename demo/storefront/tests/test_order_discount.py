"""Tests for promo discount applied to orders and cleared after checkout."""

import pytest


@pytest.mark.behavioral
def test_order_with_save10_and_promo_cleared(client):
    """Order with SAVE10 records 106.20 and clears promo for the next order (118.00)."""
    client.post("/cart/add", data={"product_id": 1, "quantity": 1})
    client.post("/cart/promo", data={"promo_code": "SAVE10"})
    resp1 = client.post("/checkout", follow_redirects=True)
    assert resp1.status_code == 200
    body1 = resp1.get_data(as_text=True)
    assert "106.20" in body1
    assert "Invoice for User_42: $106.20" in body1

    # Second order without promo should be 118.00 (promo was cleared)
    client.post("/cart/add", data={"product_id": 1, "quantity": 1})
    resp2 = client.post("/checkout", follow_redirects=True)
    assert resp2.status_code == 200
    body2 = resp2.get_data(as_text=True)
    assert "118.00" in body2
    assert "Invoice for User_42: $118.00" in body2
