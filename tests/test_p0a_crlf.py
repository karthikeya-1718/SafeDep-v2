"""Tests for CRLF line ending preservation in pre_install_repair."""

from __future__ import annotations

from pathlib import Path

from safedep.pre_install_repair import run_pre_install_repair


def test_crlf_file_preserved_after_repair(tmp_path: Path):
    """A CRLF file after pre-repair has no \\r\\r\\n and keeps the same line count."""
    v1 = tmp_path / "v1.py"
    v2 = tmp_path / "v2.py"
    client = tmp_path / "app.py"

    v1.write_text("def query(sql: str, timeout: int = 10):\n    return []\n", encoding="utf-8")
    v2.write_text("def query(sql: str):\n    return []\n", encoding="utf-8")

    orig_bytes = b"from v1 import query\r\n\r\ndef run():\r\n    return query('SELECT 1', timeout=5)\r\n"
    client.write_bytes(orig_bytes)
    orig_line_count = len(orig_bytes.splitlines())

    report = run_pre_install_repair(v1, v2, client, action="apply_only")
    assert report.applied is True

    new_bytes = client.read_bytes()
    assert b"\r\r\n" not in new_bytes
    assert len(new_bytes.splitlines()) == orig_line_count
    assert b"\r\n" in new_bytes
