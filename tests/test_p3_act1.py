"""P3 Act 1 test: pre-repair on a copy of demo/storefront for shopkit 1.0.0 -> 2.1.0."""

from __future__ import annotations

import ast
import py_compile
import shutil
from pathlib import Path

from safedep.pre_install_repair import run_pre_install_repair


def _snapshot_tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes()
        for p in sorted(root.rglob("*.py"))
    }


def _find_calls(py_file: Path, target_name: str) -> list[tuple[int, str]]:
    src = py_file.read_text(encoding="utf-8")
    tree = ast.parse(src)
    hits: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn_name = (
                node.func.id
                if isinstance(node.func, ast.Name)
                else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
            )
            if fn_name == target_name:
                seg = ast.get_source_segment(src, node) or ""
                hits.append((node.lineno, seg))
    return hits


def test_p3_act1_pre_repair_v1_to_v2_1(tmp_path: Path):
    """Act 1: 1.0.0 -> 2.1.0 produces exactly 9 edits and leaves 2 execute_query calls untouched."""
    repo_root = Path(__file__).resolve().parent.parent
    demo_storefront = repo_root / "demo" / "storefront"
    v1_path = repo_root / "demo" / "shopkit_v1" / "shopkit"
    v2_1_path = repo_root / "demo" / "shopkit_v2_1" / "shopkit"

    orig_before = _snapshot_tree_bytes(demo_storefront)

    tmp_storefront = tmp_path / "storefront"
    shutil.copytree(demo_storefront, tmp_storefront)
    client_app = tmp_storefront / "app"

    # Snapshot affected calls in the copy before repair
    db_helpers_before = _find_calls(client_app / "helpers" / "db_helpers.py", "execute_query")
    search_svc_before = _find_calls(client_app / "services" / "search_service.py", "execute_query")
    untouched_before = [
        ("helpers/db_helpers.py", ln, seg)
        for ln, seg in db_helpers_before
        if "timeout" not in seg
    ] + [
        ("services/search_service.py", ln, seg)
        for ln, seg in search_svc_before
        if "timeout" not in seg
    ]
    assert len(untouched_before) == 2

    report = run_pre_install_repair(
        old_path=v1_path,
        new_path=v2_1_path,
        client_path=client_app,
        action="apply_only",
        library_name="shopkit",
        project_root=tmp_storefront,
    )

    assert report.applied is True
    assert report.applied_count == 9
    assert report.manual_count == 0
    assert report.failed_count == 0

    # Verify the 2 unaffected execute_query calls are untouched verbatim
    db_helpers_after = _find_calls(client_app / "helpers" / "db_helpers.py", "execute_query")
    search_svc_after = _find_calls(client_app / "services" / "search_service.py", "execute_query")
    untouched_after = [
        ("helpers/db_helpers.py", ln, seg)
        for ln, seg in db_helpers_after
        if "timeout" not in seg
    ] + [
        ("services/search_service.py", ln, seg)
        for ln, seg in search_svc_after
        if "timeout" not in seg
    ]
    assert (demo_storefront / "app" / "services" / "search_service.py").read_bytes() == (
        client_app / "services" / "search_service.py"
    ).read_bytes()
    for rel, ln, orig_seg in untouched_before:
        assert (rel, ln, orig_seg) in untouched_after

    # Verify all repaired files parse and compile cleanly
    for fp in report.patched_files.keys():
        p = Path(fp)
        ast.parse(p.read_text(encoding="utf-8"))
        py_compile.compile(str(p), doraise=True)

    # Verify original demo/storefront is completely unchanged
    orig_after = _snapshot_tree_bytes(demo_storefront)
    assert orig_before == orig_after
