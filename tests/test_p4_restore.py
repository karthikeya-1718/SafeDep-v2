"""Tests for P4: archiving old library source and restoring self-contained removed functions."""

from __future__ import annotations

import ast
import io
import shutil
from pathlib import Path

from safedep.pre_install_repair import run_pre_install_repair
from safedep.restorer import archive_old_library, extract_self_contained_function
from safedep.snapshot import restore_snapshot


def _make_lib(root: Path, name: str, version: str, code: str) -> Path:
    pkg = root / name
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{version}"\n' + code, encoding="utf-8")
    return pkg


def test_restore_yes_writes_module_archives_old_lib_and_rewrites_import(tmp_path: Path):
    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "RATE = 0.25\n\ndef dropped(x: float) -> float:\n    return x * RATE\n",
    )
    new_lib = _make_lib(tmp_path / "new", "mylib", "2.0.0", "")
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    svc.write_text("from mylib import dropped\n\ndef run(v):\n    return dropped(v)\n", encoding="utf-8")

    report = run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=True,
    )
    assert report.applied is True
    assert (proj / ".safedep" / "libs" / "mylib" / "1.0.0" / "__init__.py").is_file()
    restored = client / "_safedep_restored.py"
    assert restored.is_file()
    restored_src = restored.read_text(encoding="utf-8")
    assert "def dropped(" in restored_src
    assert "RATE = 0.25" in restored_src
    svc_src = svc.read_text(encoding="utf-8")
    assert "from app._safedep_restored import dropped" in svc_src or "from _safedep_restored import dropped" in svc_src
    ast.parse(svc_src)


def test_restore_no_changes_nothing(tmp_path: Path, monkeypatch):
    old_lib = _make_lib(tmp_path / "old", "mylib", "1.0.0", "def dropped(x):\n    return x + 1\n")
    new_lib = _make_lib(tmp_path / "new", "mylib", "2.0.0", "")
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    orig_bytes = b"from mylib import dropped\r\n\r\ndef run(v):\r\n    return dropped(v)\r\n"
    svc.write_bytes(orig_bytes)

    monkeypatch.setattr("sys.stdin", io.StringIO(""))  # no input == No
    run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=False,
    )
    assert not (client / "_safedep_restored.py").exists()
    assert svc.read_bytes() == orig_bytes


def test_not_self_contained_stays_manual(tmp_path: Path):
    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "import os\n\ndef non_portable(x):\n    return os.path.join('a', x)\n",
    )
    res = extract_self_contained_function(old_lib, "non_portable")
    assert res is None


def test_mixed_import_line_keeps_other_names(tmp_path: Path):
    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "def keep_fn(x):\n    return x\n\ndef drop_fn(x):\n    return x * 2\n",
    )
    new_lib = _make_lib(tmp_path / "new", "mylib", "2.0.0", "def keep_fn(x):\n    return x\n")
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    svc.write_text(
        "from mylib import keep_fn, drop_fn\n\ndef run(v):\n    return keep_fn(v) + drop_fn(v)\n",
        encoding="utf-8",
    )

    run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=True,
    )
    svc_src = svc.read_text(encoding="utf-8")
    assert "from mylib import keep_fn" in svc_src
    assert "drop_fn" not in svc_src.splitlines()[0]
    assert "import drop_fn" in svc_src
    ast.parse(svc_src)


def test_snapshot_restore_undoes_restored_module(tmp_path: Path):
    old_lib = _make_lib(tmp_path / "old", "mylib", "1.0.0", "def dropped(x):\n    return x\n")
    new_lib = _make_lib(tmp_path / "new", "mylib", "2.0.0", "")
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    orig_bytes = b"from mylib import dropped\r\n\r\ndef run(v):\r\n    return dropped(v)\r\n"
    svc.write_bytes(orig_bytes)

    report = run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=True,
    )
    assert report.snapshot_id is not None
    assert (client / "_safedep_restored.py").exists()

    restore_snapshot(proj, report.snapshot_id)
    assert not (client / "_safedep_restored.py").exists()
    assert svc.read_bytes() == orig_bytes


def test_demo_act2_v2_1_to_v2_1_1_restores_format_invoice(tmp_path: Path):
    repo_root = Path(__file__).resolve().parent.parent
    demo_storefront = repo_root / "demo" / "storefront"
    v1 = repo_root / "demo" / "shopkit_v1" / "shopkit"
    v2_1 = repo_root / "demo" / "shopkit_v2_1" / "shopkit"
    v2_1_1 = repo_root / "demo" / "shopkit_v2_1_1" / "shopkit"

    tmp_sf = tmp_path / "storefront"
    shutil.copytree(demo_storefront, tmp_sf)
    client_app = tmp_sf / "app"

    # Act 1 first
    rep1 = run_pre_install_repair(v1, v2_1, client_app, action="apply_only", library_name="shopkit", project_root=tmp_sf)
    assert rep1.applied_count == 9

    # Act 2: 2.1.0 -> 2.1.1 with yes=True restores legacy_discount
    rep2 = run_pre_install_repair(
        v2_1,
        v2_1_1,
        client_app,
        action="apply_only",
        library_name="shopkit",
        project_root=tmp_sf,
        yes=True,
    )
    assert rep2.applied_count == 2
    assert (client_app / "_safedep_restored.py").is_file()
    restored_src = (client_app / "_safedep_restored.py").read_text(encoding="utf-8")
    assert "def legacy_discount(" in restored_src
    order_src = (client_app / "services" / "order_service.py").read_text(encoding="utf-8")
    assert "from shopkit import fetch_user_profile, format_invoice" in order_src
    assert (tmp_sf / ".safedep" / "libs" / "shopkit" / "2.1.0" / "__init__.py").is_file()
    ast.parse(order_src)


def test_restore_input_oserror_treated_as_no(tmp_path: Path, monkeypatch):
    old_lib = _make_lib(tmp_path / "old", "mylib", "1.0.0", "def dropped(x):\n    return x + 1\n")
    new_lib = _make_lib(tmp_path / "new", "mylib", "2.0.0", "")
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    orig_bytes = b"from mylib import dropped\r\n\r\ndef run(v):\r\n    return dropped(v)\r\n"
    svc.write_bytes(orig_bytes)

    def _raise_oserror(_prompt=""):
        raise OSError("stdin unreadable")

    monkeypatch.setattr("builtins.input", _raise_oserror)
    run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=False,
    )
    assert not (client / "_safedep_restored.py").exists()
    assert svc.read_bytes() == orig_bytes
