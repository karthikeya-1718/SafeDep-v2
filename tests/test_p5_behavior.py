"""Tests for P5: restoring changed library functions in post-repair."""

from __future__ import annotations

import ast
import io
import os
from pathlib import Path

from safedep.post_install_repair import run_post_install_repair


def _setup_case(
    tmp_path: Path,
    *,
    old_lib_code: str,
    new_lib_code: str,
    client_code: str,
    test_code: str,
    existing_restored: str = "",
):
    # Installed "new" library on sys.path (different dir name so it's not under client)
    inst_root = tmp_path / "installed_site"
    new_pkg = inst_root / "fakelib"
    new_pkg.mkdir(parents=True)
    (new_pkg / "__init__.py").write_text('__version__ = "2.1.1"\n' + new_lib_code, encoding="utf-8")

    # Project with archived old library under .safedep/libs/fakelib/2.1.0/
    proj = tmp_path / "proj"
    old_pkg = proj / ".safedep" / "libs" / "fakelib" / "2.1.0"
    old_pkg.mkdir(parents=True)
    (old_pkg / "__init__.py").write_text('__version__ = "2.1.0"\n' + old_lib_code, encoding="utf-8")

    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    if existing_restored:
        (client / "_safedep_restored.py").write_text(existing_restored, encoding="utf-8")

    svc = client / "svc.py"
    svc.write_bytes(client_code.encode("utf-8"))

    test_file = proj / "test_svc.py"
    test_file.write_text(test_code, encoding="utf-8")
    return inst_root, proj, client, svc, test_file


def test_p5_restore_yes_and_keeps_existing_restored(tmp_path: Path, monkeypatch):
    old_lib = "def calc(amount: float, code: str) -> float:\n    return round(amount * 0.9, 2)\n"
    new_lib = "def calc(amount: float, code: str) -> float:\n    return round(amount * 0.8, 2)\n"
    client_code = (
        "import fakelib\r\n\r\n"
        "def apply_it(a, c):\r\n"
        "    return fakelib.calc(a, c)\r\n"
    )
    test_code = (
        "from app.svc import apply_it\n\n"
        "def test_rate():\n"
        "    assert apply_it(100.0, 'SAVE10') == 90.0\n"
    )
    existing = '"""Existing."""\n\ndef other_restored(x):\n    return x\n'
    inst_root, proj, client, svc, test_file = _setup_case(
        tmp_path,
        old_lib_code=old_lib,
        new_lib_code=new_lib,
        client_code=client_code,
        test_code=test_code,
        existing_restored=existing,
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(inst_root), str(proj)]))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client,
        cwd=proj,
        yes=True,
    )
    assert report.final_tests_passed is True
    assert report.fixed_count >= 1
    restored_src = (client / "_safedep_restored.py").read_text(encoding="utf-8")
    assert "def other_restored(" in restored_src
    assert "def calc(" in restored_src
    svc_bytes = svc.read_bytes()
    assert b"\r\r\n" not in svc_bytes
    ast.parse(svc_bytes.decode("utf-8"))


def test_p5_restore_reordered_args(tmp_path: Path, monkeypatch):
    old_lib = (
        "def discount(amount: float, code: str) -> float:\n"
        "    return round(amount * (0.9 if code == 'SAVE10' else 0.95), 2)\n"
    )
    new_lib = (
        "def discount(code: str, amount: float) -> float:\n"
        "    return round(amount * (0.8 if code == 'SAVE10' else 0.95), 2)\n"
    )
    client_code = (
        "import fakelib\r\n\r\n"
        "def apply_it(a, c):\r\n"
        "    return fakelib.discount(c, a)\r\n"
    )
    test_code = (
        "from app.svc import apply_it\n\n"
        "def test_save10():\n"
        "    assert apply_it(100.0, 'SAVE10') == 90.0\n"
    )
    inst_root, proj, client, svc, test_file = _setup_case(
        tmp_path,
        old_lib_code=old_lib,
        new_lib_code=new_lib,
        client_code=client_code,
        test_code=test_code,
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(inst_root), str(proj)]))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client,
        cwd=proj,
        yes=True,
    )
    assert report.final_tests_passed is True
    assert report.fixed_count >= 1
    assert "amount=" in svc.read_text(encoding="utf-8") and "code=" in svc.read_text(encoding="utf-8")


def test_p5_restore_no_changes_nothing(tmp_path: Path, monkeypatch):
    old_lib = "def calc(x: float) -> float:\n    return x * 2\n"
    new_lib = "def calc(x: float) -> float:\n    return x * 3\n"
    client_code = "import fakelib\r\n\r\ndef run(x):\r\n    return fakelib.calc(x)\r\n"
    test_code = "from app.svc import run\n\ndef test_calc():\n    assert run(5) == 10\n"
    inst_root, proj, client, svc, test_file = _setup_case(
        tmp_path,
        old_lib_code=old_lib,
        new_lib_code=new_lib,
        client_code=client_code,
        test_code=test_code,
    )
    orig_bytes = svc.read_bytes()
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(inst_root), str(proj)]))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))

    run_post_install_repair(
        test_target=test_file,
        client_path=client,
        cwd=proj,
        yes=False,
    )
    assert not (client / "_safedep_restored.py").exists()
    assert svc.read_bytes() == orig_bytes


def test_p5_import_inserted_after_docstring_and_future(tmp_path: Path, monkeypatch):
    old_lib = "def calc(x: float) -> float:\n    return x * 2\n"
    new_lib = "def calc(x: float) -> float:\n    return x * 3\n"
    client_code = (
        '"""Service module docstring."""\r\n'
        "\r\n"
        "from __future__ import annotations\r\n"
        "import fakelib\r\n"
        "\r\n"
        "def run(x: float) -> float:\r\n"
        "    return fakelib.calc(x)\r\n"
    )
    test_code = "from app.svc import run\n\ndef test_calc():\n    assert run(5) == 10\n"
    inst_root, proj, client, svc, test_file = _setup_case(
        tmp_path,
        old_lib_code=old_lib,
        new_lib_code=new_lib,
        client_code=client_code,
        test_code=test_code,
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(inst_root), str(proj)]))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client,
        cwd=proj,
        yes=True,
    )
    assert report.final_tests_passed is True
    svc_bytes = svc.read_bytes()
    assert b"\r\r\n" not in svc_bytes
    lines = svc_bytes.decode("utf-8").splitlines()
    assert lines[0] == '"""Service module docstring."""'
    future_idx = lines.index("from __future__ import annotations")
    imp_idx = next(i for i, l in enumerate(lines) if "_safedep_restored" in l and "import" in l)
    assert imp_idx > future_idx
    ast.parse(svc_bytes.decode("utf-8"))


def test_p5_restore_reverts_when_tests_do_not_improve(tmp_path: Path, monkeypatch):
    # Old lib ALSO fails the test (returns 77 instead of 90), so gate must revert
    old_lib = "def calc(x: float) -> float:\n    return 77.0\n"
    new_lib = "def calc(x: float) -> float:\n    return 80.0\n"
    client_code = "import fakelib\r\n\r\ndef run(x):\r\n    return fakelib.calc(x)\r\n"
    test_code = "from app.svc import run\n\ndef test_calc():\n    assert run(100.0) == 90.0\n"
    inst_root, proj, client, svc, test_file = _setup_case(
        tmp_path,
        old_lib_code=old_lib,
        new_lib_code=new_lib,
        client_code=client_code,
        test_code=test_code,
    )
    orig_bytes = svc.read_bytes()
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(inst_root), str(proj)]))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client,
        cwd=proj,
        yes=True,
    )
    assert report.final_tests_passed is False
    assert not (client / "_safedep_restored.py").exists()
    assert svc.read_bytes() == orig_bytes


def test_p5_import_inserted_after_docstring_and_future(tmp_path: Path, monkeypatch):
    old_lib = "def calc(x: float) -> float:\n    return x * 2\n"
    new_lib = "def calc(x: float) -> float:\n    return x * 3\n"
    client_code = (
        '"""Service module docstring."""\r\n'
        "\r\n"
        "from __future__ import annotations\r\n"
        "import fakelib\r\n"
        "\r\n"
        "def run(x: float) -> float:\r\n"
        "    return fakelib.calc(x)\r\n"
    )
    test_code = "from app.svc import run\n\ndef test_calc():\n    assert run(5) == 10\n"
    inst_root, proj, client, svc, test_file = _setup_case(
        tmp_path,
        old_lib_code=old_lib,
        new_lib_code=new_lib,
        client_code=client_code,
        test_code=test_code,
    )
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(inst_root), str(proj)]))

    report = run_post_install_repair(
        test_target=test_file,
        client_path=client,
        cwd=proj,
        yes=True,
    )
    assert report.final_tests_passed is True
    svc_bytes = svc.read_bytes()
    assert b"\r\r\n" not in svc_bytes
    lines = svc_bytes.decode("utf-8").splitlines()
    assert lines[0] == '"""Service module docstring."""'
    future_idx = lines.index("from __future__ import annotations")
    imp_idx = next(i for i, l in enumerate(lines) if "_safedep_restored" in l and "import" in l)
    assert imp_idx > future_idx
    ast.parse(svc_bytes.decode("utf-8"))
