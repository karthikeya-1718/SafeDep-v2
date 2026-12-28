"""Tests for P0b housekeeping: SAFEDEP_NO_DOTENV, health_check --tests, and demo2 NameError fix."""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from demo.tools.health_check import run_health_check
from main import _demo2_run_repair


def test_safedep_no_dotenv_prevents_key_reload():
    """Subprocess running main.py --help with SAFEDEP_NO_DOTENV=1 and GROQ_API_KEY unset keeps it unset."""
    repo_root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env.pop("GROQ_API_KEY", None)
    env["SAFEDEP_NO_DOTENV"] = "1"

    code = (
        "import os, subprocess, sys; "
        "import safedep.patcher; "
        "print('PRESENT' if 'GROQ_API_KEY' in os.environ else 'ABSENT')"
    )
    res = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert res.stdout.strip() == "ABSENT"

    help_res = subprocess.run(
        [sys.executable, str(repo_root / "main.py"), "--help"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert help_res.returncode == 0


def test_health_check_with_tests_flag(tmp_path: Path):
    """health_check.py --tests runs pytest and prints TESTS: N passed, M failed."""
    proj = tmp_path / "proj"
    proj.mkdir()
    tests_dir = proj / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_sample.py").write_text(
        "def test_ok():\n    assert 1 == 1\n\ndef test_bad():\n    assert 1 == 2\n",
        encoding="utf-8",
    )

    with patch("demo.tools.health_check.subprocess.run") as mock_run:
        probe_proc = argparse.Namespace(
            returncode=0,
            stdout='{"startup_ok": true, "routes": [{"method": "GET", "path": "/", "status": 200}]}',
            stderr="",
        )
        pytest_proc = argparse.Namespace(
            returncode=1,
            stdout="1 failed, 1 passed in 0.10s\n",
            stderr="",
        )
        mock_run.side_effect = [probe_proc, pytest_proc]
        code, report = run_health_check(sys.executable, str(proj), tests_path=str(tests_dir))

    assert code == 1
    assert "TESTS: 1 passed, 1 failed" in report


def test_demo2_run_repair_no_name_error(tmp_path: Path):
    """_demo2_run_repair does not raise NameError for target_python or debug_flag."""
    args = argparse.Namespace(json=False)
    with patch("main.run_post_install_repair") as mock_repair:
        mock_repair.return_value = argparse.Namespace(to_dict=lambda: {})
        with patch("main.format_post_install_report", return_value="OK"):
            _demo2_run_repair(tmp_path, tmp_path, 2, args)
    assert mock_repair.called
