"""Real-shape test for post-repair with aliased import and clean --python."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def test_post_repair_real_shape_cli(tmp_path: Path):
    """CLI post-repair patches aliased library call using clean PYTHONPATH and passes all tests."""
    lib_dir = tmp_path / "shopkit"
    lib_dir.mkdir()
    (lib_dir / "__init__.py").write_text(
        "def calculate_total(cart: list[dict]) -> float:\n"
        "    return round(sum(float(i['price']) * int(i['qty']) for i in cart), 2)\n",
        encoding="utf-8",
    )

    client_root = tmp_path / "storefront"
    app_dir = client_root / "app"
    svc_dir = app_dir / "services"
    svc_dir.mkdir(parents=True)
    (app_dir / "__init__.py").write_text("", encoding="utf-8")
    (svc_dir / "__init__.py").write_text("", encoding="utf-8")

    pricing = svc_dir / "pricing_service.py"
    pricing.write_text(
        "from shopkit import calculate_total as _shopkit_calculate_total\n\n"
        "def cart_total(cart: list[dict]) -> float:\n"
        "    return _shopkit_calculate_total(cart)\n\n"
        "def render_total_str(cart: list[dict]) -> str:\n"
        "    return f'{cart_total(cart):.2f}'\n",
        encoding="utf-8",
    )

    tests_dir = client_root / "tests"
    tests_dir.mkdir()
    test_file = tests_dir / "test_pricing.py"
    test_src = (
        "from app.services.pricing_service import cart_total, render_total_str\n\n"
        "def test_single():\n"
        "    assert cart_total([{'price': 100.0, 'qty': 1}]) == 118.0\n\n"
        "def test_multi():\n"
        "    assert cart_total([{'price': 100.0, 'qty': 2}, {'price': 50.0, 'qty': 1}]) == 295.0\n\n"
        "def test_page_str():\n"
        "    assert '118.00' in render_total_str([{'price': 100.0, 'qty': 1}])\n"
    )
    test_file.write_text(test_src, encoding="utf-8")
    orig_test_bytes = test_file.read_bytes()

    repo_root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(tmp_path), str(client_root)])

    res = subprocess.run(
        [
            sys.executable,
            str(repo_root / "main.py"),
            "post-repair",
            "--test-target",
            str(test_file),
            "--client",
            str(app_dir),
            "--python",
            sys.executable,
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, f"post-repair failed:\n{res.stdout}\n{res.stderr}"
    patched = pricing.read_text(encoding="utf-8")
    assert "return round(_shopkit_calculate_total(cart) * 1.18, 2)  # SafeDep: factor inferred from failing tests" in patched
    assert test_file.read_bytes() == orig_test_bytes
