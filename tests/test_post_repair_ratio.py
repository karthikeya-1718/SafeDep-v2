"""Tests for ratio-based post-repair, anti-cheat, and snapshot rollback."""

from __future__ import annotations

from pathlib import Path

from safedep.post_install_repair import (
    _passes_anti_cheat,
    run_post_install_repair,
)


def _make_fake_project(tmp_path: Path, expected1: float, expected2: float):
    lib_dir = tmp_path / "fakelib"
    lib_dir.mkdir()
    (lib_dir / "__init__.py").write_text(
        "def price(x: float) -> float:\n    return round(x, 2)\n",
        encoding="utf-8",
    )

    client_dir = tmp_path / "client"
    client_dir.mkdir()
    (client_dir / "__init__.py").write_text("", encoding="utf-8")
    svc = client_dir / "svc.py"
    svc.write_text(
        "from fakelib import price\n\ndef total(x: float) -> float:\n    return price(x)\n",
        encoding="utf-8",
    )

    test_file = tmp_path / "test_svc.py"
    test_file.write_text(
        "from client.svc import total\n\n"
        f"def test_one():\n    assert total(100.0) == {expected1}\n\n"
        f"def test_two():\n    assert total(200.0) == {expected2}\n",
        encoding="utf-8",
    )
    return client_dir, svc, test_file


def test_ratio_patch_applied_and_kept(tmp_path: Path, monkeypatch):
    """Consistent expected/actual ratio across >=2 assertions patches client call and passes gate."""
    client_dir, svc, test_file = _make_fake_project(tmp_path, 118.0, 236.0)
    monkeypatch.syspath_prepend(str(tmp_path))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client_dir,
        cwd=tmp_path,
    )
    assert report.final_tests_passed is True
    assert report.fixed_count >= 1
    patched = svc.read_text(encoding="utf-8")
    assert "round(price(x) * 1.18, 2)" in patched
    assert "# SafeDep: factor inferred from failing tests" in patched


def test_inconsistent_ratios_give_no_patch(tmp_path: Path, monkeypatch):
    """Inconsistent ratios across failing assertions produce no ratio patch."""
    client_dir, svc, test_file = _make_fake_project(tmp_path, 118.0, 250.0)
    orig = svc.read_bytes()
    monkeypatch.syspath_prepend(str(tmp_path))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client_dir,
        cwd=tmp_path,
    )
    assert report.final_tests_passed is False
    assert svc.read_bytes() == orig


def test_anti_cheat_rejects_hardcoded_expected_or_missing_call():
    """Anti-cheat rejects patches missing the original call or hardcoding expected values."""
    assert _passes_anti_cheat("round(price(x) * 1.18, 2)", "price", {118.0, 236.0}) is True
    assert _passes_anti_cheat("118.0", "price", {118.0, 236.0}) is False
    assert _passes_anti_cheat("price(x) + 18.0 if price(x) == 100 else 118.0", "price", {118.0}) is False
