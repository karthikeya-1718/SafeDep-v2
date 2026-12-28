"""Tests for --python forwarding and continuing past the first ratio fix."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from safedep.post_install_repair import TestSuiteResult, run_post_install_repair


def test_every_pytest_call_uses_python_arg(tmp_path: Path):
    """Every run_pytest call in run_post_install_repair receives the --python interpreter."""
    recorded_pythons: list[object] = []

    def fake_run_pytest(test_target, extra_args=None, cwd=None, env=None, python=None):
        recorded_pythons.append(python)
        return TestSuiteResult(
            passed=False,
            returncode=1,
            stdout="FAILED test_a.py::test_x - AssertionError: assert 1 == 2\n",
            stderr="",
            failed_test_names=["test_a.py::test_x"],
            total_tests=1,
            failed_count=1,
        )

    custom_py = tmp_path / "custom_python.exe"
    with patch("safedep.post_install_repair.run_pytest", side_effect=fake_run_pytest):
        run_post_install_repair(
            test_target=tmp_path / "test_a.py",
            client_path=tmp_path,
            python=custom_py,
            max_retries=1,
        )

    assert len(recorded_pythons) >= 2
    assert all(p == custom_py for p in recorded_pythons)


def test_continues_after_first_ratio_fix_and_lists_unresolved(tmp_path: Path, monkeypatch):
    """After fixing one ratio issue, post-repair continues and lists remaining unresolved tests."""
    lib_dir = tmp_path / "fakelib"
    lib_dir.mkdir()
    (lib_dir / "__init__.py").write_text(
        "def price(x: float) -> float:\n    return round(x, 2)\n"
        "def other(x: float) -> float:\n    return x\n",
        encoding="utf-8",
    )

    client_dir = tmp_path / "client"
    client_dir.mkdir()
    (client_dir / "__init__.py").write_text("", encoding="utf-8")
    svc = client_dir / "svc.py"
    svc.write_text(
        "from fakelib import price, other\n\n"
        "def total(x: float) -> float:\n    return price(x)\n\n"
        "def extra(x: float) -> float:\n    return other(x)\n",
        encoding="utf-8",
    )

    test_file = tmp_path / "test_svc.py"
    test_file.write_text(
        "from client.svc import total, extra\n\n"
        "def test_one():\n    assert total(100.0) == 118.0\n\n"
        "def test_two():\n    assert total(200.0) == 236.0\n\n"
        "def test_unresolved():\n    assert extra(10.0) == 999.0\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    report = run_post_install_repair(test_target=test_file, client_path=client_dir, cwd=tmp_path)
    assert report.fixed_count >= 1
    assert report.failed_count >= 1
    assert any("test_unresolved" in iss.test_name for iss in report.failed_issues)
