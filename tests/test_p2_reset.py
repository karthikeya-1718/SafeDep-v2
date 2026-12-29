"""Tests for demo/reset.py (loads via importlib, never touches real shopkit or storefront)."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest


def _load_reset():
    reset_path = Path(__file__).resolve().parent.parent / "demo" / "reset.py"
    spec = importlib.util.spec_from_file_location("demo_reset_mod", reset_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _init_fake_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "demo" / "storefront" / "app").mkdir(parents=True)
    (repo / "demo" / "storefront" / "app" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (repo / "demo" / "shopkit_v1").mkdir(parents=True)
    (repo / "demo" / "shopkit_v2_1").mkdir(parents=True)
    (repo / "demo" / "shopkit_v2_1_1").mkdir(parents=True)
    (repo / ".gitignore").write_text("*.ignored\n", encoding="utf-8")
    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    return repo


def _make_fake_runner(
    *,
    site_packages: Path,
    import_states: list[tuple[int, str]] | None = None,
    show_states: list[int] | None = None,
    uninstall_rc: int = 0,
    install_rc: int = 0,
    verify_json: str | None = None,
    run_git_real: bool = False,
):
    recorded: list[tuple[list[str], str | None]] = []
    imp_idx = 0
    show_idx = 0
    import_states = import_states if import_states is not None else [(1, "")]
    show_states = show_states if show_states is not None else [1]

    def runner(cmd: list[str], cwd: str | None = None, env: dict | None = None):
        nonlocal imp_idx, show_idx
        recorded.append((list(cmd), cwd))
        if cmd[0] == "git":
            if run_git_real:
                p = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)
                return SimpleNamespace(returncode=p.returncode, stdout=p.stdout, stderr=p.stderr)
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if "-m" in cmd and "pip" in cmd:
            if "uninstall" in cmd:
                return SimpleNamespace(returncode=uninstall_rc, stdout="", stderr="" if uninstall_rc == 0 else "no RECORD")
            if "show" in cmd:
                rc = show_states[min(show_idx, len(show_states) - 1)]
                show_idx += 1
                return SimpleNamespace(returncode=rc, stdout="Name: shopkit\n" if rc == 0 else "", stderr="")
            if "install" in cmd:
                return SimpleNamespace(returncode=install_rc, stdout="Successfully installed", stderr="" if install_rc == 0 else "install boom")
        if "-c" in cmd:
            snippet = cmd[cmd.index("-c") + 1]
            if "sysconfig" in snippet:
                return SimpleNamespace(returncode=0, stdout=str(site_packages) + "\n", stderr="")
            if "importlib.metadata" in snippet:
                if verify_json is not None:
                    return SimpleNamespace(returncode=0, stdout=verify_json, stderr="")
                pkg_file = str(site_packages / "shopkit" / "__init__.py")
                return SimpleNamespace(returncode=0, stdout=f'{{"meta_version": "1.0.0", "mod_version": "1.0.0", "file": {pkg_file!r}}}'.replace("'", '"'), stderr="")
            if "import shopkit" in snippet:
                rc, out = import_states[min(imp_idx, len(import_states) - 1)]
                imp_idx += 1
                return SimpleNamespace(returncode=rc, stdout=out, stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    return runner, recorded


def test_multiple_copies_uninstalled_until_clean(tmp_path: Path):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    runner, recorded = _make_fake_runner(
        site_packages=sp,
        import_states=[(0, str(sp / "shopkit" / "__init__.py")), (0, str(sp / "shopkit" / "__init__.py")), (1, "")],
        show_states=[0, 0, 1],
    )
    py = str(tmp_path / "fake_python.exe")
    rc = reset.run_reset("1.0.0", python_exe=py, repo_root=repo, runner=runner, env={})
    assert rc == 0
    uninstalls = [c for c, _ in recorded if "uninstall" in c]
    assert len(uninstalls) >= 2
    assert all(c[0] == py for c, _ in recorded if c[0] != "git")


def test_still_importable_after_cap_aborts(tmp_path: Path, capsys):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    bad_path = str(tmp_path / "outside" / "shopkit" / "__init__.py")
    runner, _ = _make_fake_runner(
        site_packages=sp,
        import_states=[(0, bad_path)],
        show_states=[0],
    )
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, max_attempts=3, env={})
    assert rc != 0
    assert bad_path in capsys.readouterr().out


def test_leftover_dist_info_without_record_deleted(tmp_path: Path):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    leftover = sp / "shopkit-9.9.9.dist-info"
    leftover.mkdir()
    (leftover / "METADATA").write_text("Name: shopkit\nVersion: 9.9.9\n", encoding="utf-8")
    runner, _ = _make_fake_runner(
        site_packages=sp,
        import_states=[(1, "")],
        show_states=[0, 1],
        uninstall_rc=1,
    )
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, env={})
    assert rc == 0
    assert not leftover.exists()


def test_wrong_version_fails(tmp_path: Path, capsys):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    import json
    bad = json.dumps({"meta_version": "2.1.0", "mod_version": "2.1.0", "file": str(sp / "shopkit" / "__init__.py")})
    runner, _ = _make_fake_runner(site_packages=sp, verify_json=bad)
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, env={})
    assert rc != 0
    out = capsys.readouterr().out
    assert "1.0.0" in out and "2.1.0" in out


def test_wrong_path_fails(tmp_path: Path, capsys):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    import json
    elsewhere = tmp_path / "elsewhere" / "shopkit" / "__init__.py"
    bad = json.dumps({"meta_version": "1.0.0", "mod_version": "1.0.0", "file": str(elsewhere)})
    runner, _ = _make_fake_runner(site_packages=sp, verify_json=bad)
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, env={})
    assert rc != 0
    assert str(elsewhere) in capsys.readouterr().out


def test_install_failure_exits_nonzero(tmp_path: Path):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    runner, _ = _make_fake_runner(site_packages=sp, install_rc=1)
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, env={})
    assert rc != 0


def test_dirty_storefront_without_yes_aborts(tmp_path: Path):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    (repo / "demo" / "storefront" / "app" / "main.py").write_text("print('dirty')\n", encoding="utf-8")
    sp = tmp_path / "sp"
    sp.mkdir()
    runner, recorded = _make_fake_runner(site_packages=sp, run_git_real=True)
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, yes=False, env={})
    assert rc != 0
    assert not any("uninstall" in c for c, _ in recorded)


def test_restore_removes_untracked_and_ignored_and_exact_clean_argv(tmp_path: Path):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    untracked = repo / "demo" / "storefront" / "untracked.py"
    ignored = repo / "demo" / "storefront" / "foo.ignored"
    untracked.write_text("x = 1\n", encoding="utf-8")
    ignored.write_text("y = 2\n", encoding="utf-8")
    sp = tmp_path / "sp"
    sp.mkdir()
    runner, recorded = _make_fake_runner(site_packages=sp, run_git_real=True)
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, runner=runner, yes=True, env={})
    assert rc == 0
    assert not untracked.exists()
    assert not ignored.exists()
    clean_cmds = [c for c, _ in recorded if c[:2] == ["git", "clean"]]
    assert ["git", "clean", "-fdx", "--", "demo/storefront"] in clean_cmds


def test_copy_to_recreates_and_unsafe_rejected(tmp_path: Path):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    sp = tmp_path / "sp"
    sp.mkdir()
    runner, recorded = _make_fake_runner(site_packages=sp, run_git_real=True)

    # Unsafe: inside repo
    rc_in = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, copy_to=repo / "sub", runner=runner, yes=True, env={})
    assert rc_in != 0
    # Unsafe: contains repo
    rc_parent = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, copy_to=tmp_path, runner=runner, yes=True, env={})
    assert rc_parent != 0
    assert not any("uninstall" in c for c, _ in recorded)

    dest = tmp_path / "copy_dest"
    dest.mkdir()
    stale = dest / "stale.txt"
    stale.write_text("old", encoding="utf-8")
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, copy_to=dest, runner=runner, yes=True, env={})
    assert rc == 0
    assert not stale.exists()
    assert (dest / "app" / "main.py").is_file()


def test_dry_run_changes_nothing(tmp_path: Path, capsys):
    reset = _load_reset()
    repo = _init_fake_repo(tmp_path)
    untracked = repo / "demo" / "storefront" / "keep_me.py"
    untracked.write_text("z = 3\n", encoding="utf-8")
    sp = tmp_path / "sp"
    sp.mkdir()
    dest = tmp_path / "should_not_exist"
    runner, recorded = _make_fake_runner(site_packages=sp, run_git_real=True)
    rc = reset.run_reset("1.0.0", python_exe="py", repo_root=repo, copy_to=dest, dry_run=True, runner=runner, env={})
    assert rc == 0
    assert untracked.exists()
    assert not dest.exists()
    assert not any("uninstall" in c or "install" in c for c, _ in recorded)
    assert any(c[:3] == ["git", "clean", "-ndx"] for c, _ in recorded)
    assert "keep_me.py" in capsys.readouterr().out
