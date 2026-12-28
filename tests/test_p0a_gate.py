"""Tests for post_install_repair pytest gate, collection errors, and ast.parse."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock, patch

from safedep.post_install_repair import run_post_install_repair, run_pytest


def test_collection_error_is_treated_as_failure(tmp_path: Path):
    """Simulated pytest output with a collection/load error is not an improvement."""
    mock_proc = MagicMock()
    mock_proc.returncode = 2
    mock_proc.stdout = "ERROR collecting test_app.py\n!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
    mock_proc.stderr = ""

    with patch("subprocess.run", return_value=mock_proc):
        res = run_pytest(tmp_path)

    assert res.passed is False
    assert res.has_collection_error is True
    assert res.failed_count >= 1


def test_syntax_error_patch_is_reverted(tmp_path: Path, monkeypatch):
    """A patch producing a SyntaxError is rejected and original bytes are restored."""
    lib_dir = tmp_path / "fakelib"
    lib_dir.mkdir()
    (lib_dir / "__init__.py").write_text("def price(x: float) -> float:\n    return x\n", encoding="utf-8")

    client_dir = tmp_path / "client"
    client_dir.mkdir()
    (client_dir / "__init__.py").write_text("", encoding="utf-8")
    svc = client_dir / "svc.py"
    orig_src = "from fakelib import price\n\ndef total(x: float) -> dict:\n    return {'total': price(x), 'n': 1}\n"
    svc.write_text(orig_src, encoding="utf-8")
    orig_bytes = svc.read_bytes()

    test_file = tmp_path / "test_svc.py"
    test_file.write_text(
        "from client.svc import total\n\n"
        "def test_one():\n    assert total(100.0)['total'] == 118.0\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    with patch("safedep.post_install_repair.propose_patch", return_value="return {'total': round(price(x) * 1.18, 2)  # bad, 'n': 1}"):
        report = run_post_install_repair(test_target=test_file, client_path=client_dir, cwd=tmp_path)

    assert report.final_tests_passed is False
    assert svc.read_bytes() == orig_bytes
