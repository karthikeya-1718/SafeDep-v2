"""AST Diff Viewer route for explaining SafeDep's static analysis."""

from __future__ import annotations

import sys
from pathlib import Path
from flask import Blueprint, render_template, request

ast_diff_bp = Blueprint("ast_diff", __name__)


@ast_diff_bp.route("/ast-diff")
def ast_diff_view():
    """Render an interactive side-by-side AST diff of ShopKit versions."""
    repo_root = Path(__file__).resolve().parents[4]
    if str(repo_root) not in sys.path:
        sys.path.insert(0, str(repo_root))

    from safedep.api_diff import get_breaking_changes

    target = request.args.get("target", "v2_1")
    v1_path = repo_root / "demo" / "shopkit_v1" / "shopkit"
    if target == "v2_1_1":
        v2_path = repo_root / "demo" / "shopkit_v2_1_1" / "shopkit"
        target_label = "v2.1.1 (Removed Method + Behavioral)"
    else:
        target = "v2_1"
        v2_path = repo_root / "demo" / "shopkit_v2_1" / "shopkit"
        target_label = "v2.1.0 (Syntactic Changes)"

    diff_result = get_breaking_changes(v1_path, v2_path)

    return render_template(
        "ast_diff.html",
        diff=diff_result,
        target=target,
        target_label=target_label,
    )
