"""Tests for manual kit discount rates read from shopkit_v1."""

from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path


def test_manual_kit_save10_gives_90_for_100(tmp_path: Path, monkeypatch):
    """apply_legacy_discount_fix.py reads rates from shopkit_v1 so SAVE10 gives 90.0 for 100."""
    repo_root = Path(__file__).resolve().parent.parent
    demo_storefront = repo_root / "demo" / "storefront"
    fix_script = repo_root / "demo" / "manual_fixes" / "apply_legacy_discount_fix.py"

    tmp_storefront = tmp_path / "storefront"
    shutil.copytree(demo_storefront, tmp_storefront)

    res = subprocess.run(
        [sys.executable, str(fix_script), "--project", str(tmp_storefront), "--yes"],
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"Script failed: {res.stderr}\n{res.stdout}"

    monkeypatch.syspath_prepend(str(tmp_storefront))
    pricing_path = tmp_storefront / "app" / "services" / "pricing_service.py"
    spec = importlib.util.spec_from_file_location("test_pricing_service", pricing_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    assert mod.apply_discount_code(100.0, "SAVE10") == 90.0
