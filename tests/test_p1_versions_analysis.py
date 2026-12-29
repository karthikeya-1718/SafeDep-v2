"""Tests for 1.0.0 -> 2.1.0 and 2.1.0 -> 2.1.1 analysis on a copy of demo/storefront/app."""

from __future__ import annotations

import shutil
from pathlib import Path

from safedep.api_diff import get_breaking_changes
from safedep.call_graph import get_affected_call_sites


def test_p1_versions_analysis(tmp_path: Path):
    repo_root = Path(__file__).resolve().parent.parent
    v1 = repo_root / "demo" / "shopkit_v1" / "shopkit"
    v2_1 = repo_root / "demo" / "shopkit_v2_1" / "shopkit"
    v2_1_1 = repo_root / "demo" / "shopkit_v2_1_1" / "shopkit"

    app_copy = tmp_path / "app"
    shutil.copytree(repo_root / "demo" / "storefront" / "app", app_copy)

    # 1.0.0 -> 2.1.0: 9 breaking call sites (6 fetch_user_profile, 3 execute_query with timeout)
    diff_1 = get_breaking_changes(v1, v2_1)
    sites_1 = get_affected_call_sites(app_copy, diff_1, library_name="shopkit")
    assert len(sites_1) == 9
    assert sum(1 for s in sites_1 if s.get("callee_name") == "fetch_user_profile") == 6
    assert sum(1 for s in sites_1 if s.get("callee_name") == "execute_query") == 3

    # 2.1.0 -> 2.1.1: 2 auto-fixable (set_notification_channel with no arg, format_invoice), 1 removed (legacy_discount)
    diff_2 = get_breaking_changes(v2_1, v2_1_1)
    assert any(r.get("name") == "legacy_discount" for r in diff_2.get("removed_functions", []))
    sites_2 = get_affected_call_sites(app_copy, diff_2, library_name="shopkit")
    auto_2 = [s for s in sites_2 if not s.get("is_removal")]
    rem_2 = [s for s in sites_2 if s.get("is_removal")]
    assert len(auto_2) == 2
    assert len(rem_2) == 1
    assert rem_2[0].get("callee_name") == "legacy_discount"
    assert not any(s.get("callee_name") == "calculate_total" for s in sites_2)
