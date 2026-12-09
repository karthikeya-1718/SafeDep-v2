"""Tests for safedep.diff_report standalone HTML generator."""

from __future__ import annotations

import re
from pathlib import Path

from safedep.diff_report import build_diff_html


def test_diff_report_two_pairs_differ(tmp_path: Path):
    """Two pairs of tiny fake libraries produce different HTML reports."""
    v1_a = tmp_path / "v1_a.py"
    v2_a = tmp_path / "v2_a.py"
    v1_a.write_text("def alpha(x: int) -> int:\n    return x\n", encoding="utf-8")
    v2_a.write_text("def alpha(x: int, y: int) -> int:\n    return x + y\n", encoding="utf-8")

    v1_b = tmp_path / "v1_b.py"
    v2_b = tmp_path / "v2_b.py"
    v1_b.write_text("def beta(name: str) -> str:\n    return name\n", encoding="utf-8")
    v2_b.write_text("def gamma(name: str) -> str:\n    return name\n", encoding="utf-8")

    html_a = build_diff_html(v1_a, v2_a, "1.0", "2.0")
    html_b = build_diff_html(v1_b, v2_b, "1.0", "2.0")

    assert html_a != html_b
    assert "alpha" in html_a
    assert "beta" in html_b
    assert "alpha" not in html_b


def test_diff_report_v1_to_v2_mentions_fetch_user_profile():
    """v1 -> v2_1 report mentions fetch_user_profile."""
    repo_root = Path(__file__).resolve().parent.parent
    v1 = repo_root / "demo" / "shopkit_v1" / "shopkit"
    v2 = repo_root / "demo" / "shopkit_v2_1" / "shopkit"
    html = build_diff_html(v1, v2, "v1.0.0", "v2.1.0")
    assert "fetch_user_profile" in html


def test_diff_report_no_external_hosts_and_inputs_untouched(tmp_path: Path):
    """Generated HTML has no external http/https hosts and does not modify inputs."""
    v1 = tmp_path / "lib_v1.py"
    v2 = tmp_path / "lib_v2.py"
    v1_src = "def foo(a: int) -> int:\n    return a\n"
    v2_src = "def foo(a: int, b: int) -> int:\n    return a + b\n"
    v1.write_text(v1_src, encoding="utf-8")
    v2.write_text(v2_src, encoding="utf-8")

    html = build_diff_html(v1, v2, "v1", "v2")

    assert not re.search(r"https?://", html), "HTML must not reference external http/https URLs"
    assert v1.read_text(encoding="utf-8") == v1_src
    assert v2.read_text(encoding="utf-8") == v2_src


def test_prerepair_header_breaking_vs_clean(tmp_path: Path):
    """pre-repair header reports BREAKING CHANGES DETECTED when >0 and CLEAN when 0."""
    from safedep.pre_install_repair import format_pre_install_report, run_pre_install_repair

    v1 = tmp_path / "v1.py"
    v2_break = tmp_path / "v2_break.py"
    v2_clean = tmp_path / "v2_clean.py"
    client = tmp_path / "app.py"

    v1.write_text("def greet(name: str) -> str:\n    return name\n", encoding="utf-8")
    v2_break.write_text("def greet(name: str, title: str) -> str:\n    return name\n", encoding="utf-8")
    v2_clean.write_text("def greet(name: str) -> str:\n    return name\n", encoding="utf-8")
    client.write_text("greet('hi')\n", encoding="utf-8")

    rep_break = run_pre_install_repair(v1, v2_break, client, action="report_only")
    out_break = format_pre_install_report(rep_break)
    assert "BREAKING CHANGES DETECTED" in out_break
    assert "Total Breaking Changes: 1" in out_break

    rep_clean = run_pre_install_repair(v1, v2_clean, client, action="report_only")
    out_clean = format_pre_install_report(rep_clean)
    assert "CLEAN - NO BREAKING CHANGES" in out_clean
    assert "Total Breaking Changes: 0" in out_clean
