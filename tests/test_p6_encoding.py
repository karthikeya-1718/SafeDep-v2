"""Tests for UTF-8 subprocess capture with non-ASCII output (₹, emoji)."""

from __future__ import annotations

from pathlib import Path

from safedep.post_install_repair import run_pytest


def test_run_pytest_captures_non_ascii_output(tmp_path: Path):
    """A child test run that prints ₹ and emoji is captured without UnicodeDecodeError."""
    test_file = tmp_path / "test_unicode.py"
    test_file.write_text(
        "def test_unicode_fail():\n"
        "    assert '\u20b9106.20' in '\u20b994.40 \U0001f3ea'\n",
        encoding="utf-8",
    )
    res = run_pytest(test_file, cwd=tmp_path)
    assert res.passed is False
    assert isinstance(res.stdout, str)
    assert isinstance(res.stderr, str)
    assert "\u20b9" in res.stdout
