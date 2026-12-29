"""Reset demo/storefront and install a clean ShopKit version in a target Python.

Usage:
    python demo/reset.py --version {1.0.0|2.1.0|2.1.1} [--python PATH] [--copy-to PATH] [--yes] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Optional

VERSION_FOLDERS: dict[str, str] = {
    "1.0.0": "demo/shopkit_v1",
    "2.1.0": "demo/shopkit_v2_1",
    "2.1.1": "demo/shopkit_v2_1_1",
}


def _default_runner(
    cmd: list[str],
    cwd: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
) -> Any:
    return subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True, check=False)


def _is_unsafe_copy_target(copy_to: Path, repo_root: Path) -> bool:
    target = copy_to.resolve()
    root = repo_root.resolve()
    if target == root:
        return True
    if root in target.parents:
        return True
    if target in root.parents:
        return True
    return False


def _get_site_packages(python_exe: str, runner: Callable, cwd_outside: str, env: dict[str, str]) -> list[Path]:
    code = (
        "import sysconfig, site, os; "
        "paths = [sysconfig.get_paths().get('purelib',''), sysconfig.get_paths().get('platlib','')]; "
        "usp = getattr(site, 'getusersitepackages', lambda: '')() if getattr(site, 'ENABLE_USER_SITE', False) else ''; "
        "paths.append(usp if isinstance(usp, str) else ''); "
        "print(os.pathsep.join(dict.fromkeys(p for p in paths if p)))"
    )
    res = runner([python_exe, "-c", code], cwd=cwd_outside, env=env)
    if res.returncode != 0:
        return []
    raw = res.stdout.strip()
    if not raw:
        return []
    sep = os.pathsep if os.pathsep in raw else "\n"
    return [Path(p.strip()).resolve() for p in raw.split(sep) if p.strip()]


def _is_inside_site_packages(path: Path, site_packages: list[Path]) -> bool:
    p = path.resolve()
    for sp in site_packages:
        sp_res = sp.resolve()
        if p == sp_res or sp_res in p.parents:
            return True
    return False


def _remove_leftover_shopkit(site_packages: list[Path]) -> list[Path]:
    removed: list[Path] = []
    for sp in site_packages:
        if not sp.is_dir():
            continue
        for entry in list(sp.iterdir()):
            if entry.name == "shopkit" or (
                entry.name.startswith("shopkit-") and entry.name.endswith(".dist-info")
            ):
                if entry.is_dir():
                    shutil.rmtree(entry, ignore_errors=False)
                else:
                    entry.unlink()
                print(f"[CLEANUP] Removed leftover: {entry}")
                removed.append(entry)
    return removed


def _check_import_shopkit(python_exe: str, runner: Callable, cwd_outside: str, env: dict[str, str]) -> tuple[bool, str]:
    res = runner(
        [python_exe, "-c", "import shopkit; print(getattr(shopkit, '__file__', ''))"],
        cwd=cwd_outside,
        env=env,
    )
    return (res.returncode == 0), (res.stdout.strip() or res.stderr.strip())


def _check_pip_show(python_exe: str, runner: Callable, cwd_outside: str, env: dict[str, str]) -> bool:
    res = runner([python_exe, "-m", "pip", "show", "shopkit"], cwd=cwd_outside, env=env)
    return res.returncode == 0


def run_reset(
    version: str,
    *,
    python_exe: Optional[str] = None,
    copy_to: Optional[Path | str] = None,
    yes: bool = False,
    dry_run: bool = False,
    repo_root: Optional[Path | str] = None,
    runner: Optional[Callable] = None,
    max_attempts: int = 5,
    env: Optional[dict[str, str]] = None,
) -> int:
    if version not in VERSION_FOLDERS:
        print(f"[ERROR] Unsupported version: {version}. Choose from {sorted(VERSION_FOLDERS.keys())}")
        return 1

    root = Path(repo_root).resolve() if repo_root else Path(__file__).resolve().parent.parent
    py = str(python_exe or sys.executable)
    run = runner or _default_runner
    proc_env = dict(os.environ if env is None else env)
    cwd_outside = tempfile.gettempdir()
    folder_path = root / VERSION_FOLDERS[version]

    # 0. Validate --copy-to before any change
    copy_dest: Optional[Path] = None
    if copy_to is not None:
        copy_dest = Path(copy_to)
        if _is_unsafe_copy_target(copy_dest, root):
            print(f"[ERROR] Unsafe --copy-to path (inside or contains repo root): {copy_dest}")
            return 1

    # 1. Safety: check dirty demo/storefront
    st = run(["git", "status", "--porcelain", "--", "demo/storefront"], cwd=str(root), env=proc_env)
    if st.returncode != 0:
        print(f"[ERROR] git status failed: {st.stderr.strip()}")
        return 1
    if st.stdout.strip():
        print("[WARN] Uncommitted changes in demo/storefront:")
        print(st.stdout.rstrip())
        if not dry_run and not yes:
            print("[ABORT] Refusing to overwrite dirty demo/storefront without --yes.")
            return 1

    if dry_run:
        print(f"[DRY-RUN] Would uninstall all copies of shopkit using: {py}")
        print("[DRY-RUN] Would run: git restore --source=HEAD --staged --worktree -- demo/storefront")
        clean_preview = run(["git", "clean", "-ndx", "--", "demo/storefront"], cwd=str(root), env=proc_env)
        print("[DRY-RUN] Would delete (git clean -ndx -- demo/storefront):")
        if clean_preview.stdout.strip():
            print(clean_preview.stdout.rstrip())
        else:
            print("  (nothing to clean)")
        print(f"[DRY-RUN] Would install {folder_path} using: {py} -m pip install")
        if copy_dest is not None:
            print(f"[DRY-RUN] Would recreate copy at: {copy_dest}")
        return 0

    # 2. Check PYTHONPATH before uninstalling
    pp = proc_env.get("PYTHONPATH", "")
    if pp:
        print(f"[INFO] PYTHONPATH is set: {pp}")
        if "demo" in pp.lower():
            can_imp, imp_path = _check_import_shopkit(py, run, cwd_outside, proc_env)
            if can_imp:
                print(f"[ABORT] PYTHONPATH points into a demo folder and shopkit still imports from: {imp_path}")
                return 1

    site_packages = _get_site_packages(py, run, cwd_outside, proc_env)

    # Repeat pip uninstall until both import and pip show fail (capped)
    attempts = 0
    while True:
        can_imp, imp_path = _check_import_shopkit(py, run, cwd_outside, proc_env)
        shown = _check_pip_show(py, run, cwd_outside, proc_env)
        if not can_imp and not shown:
            break
        if attempts >= max_attempts:
            print(
                f"[ABORT] shopkit still present after {max_attempts} uninstall attempts. "
                f"Importable={can_imp} ({imp_path}), pip_show={shown}"
            )
            return 1
        attempts += 1
        un = run([py, "-m", "pip", "uninstall", "-y", "shopkit"], cwd=cwd_outside, env=proc_env)
        if un.returncode != 0 or "no RECORD" in (un.stdout + un.stderr):
            removed = _remove_leftover_shopkit(site_packages)
            if not removed and un.returncode != 0:
                print(f"[ERROR] pip uninstall failed: {(un.stderr or un.stdout).strip()}")
                return 1

    # 3. Restore demo/storefront
    res_restore = run(
        ["git", "restore", "--source=HEAD", "--staged", "--worktree", "--", "demo/storefront"],
        cwd=str(root),
        env=proc_env,
    )
    if res_restore.returncode != 0:
        print(f"[ERROR] git restore failed: {res_restore.stderr.strip()}")
        return 1

    res_clean = run(
        ["git", "clean", "-fdx", "--", "demo/storefront"],
        cwd=str(root),
        env=proc_env,
    )
    if res_clean.returncode != 0:
        print(f"[ERROR] git clean failed: {res_clean.stderr.strip()}")
        return 1

    # 4. Normal (non-editable) install of chosen folder
    res_inst = run([py, "-m", "pip", "install", "--no-deps", str(folder_path)], cwd=str(root), env=proc_env)
    if res_inst.returncode != 0:
        res_inst = run(
            [py, "-m", "pip", "install", "--no-deps", "--no-build-isolation", str(folder_path)],
            cwd=str(root),
            env=proc_env,
        )
    if res_inst.returncode != 0:
        print(f"[ERROR] pip install failed for {folder_path}: {(res_inst.stderr or res_inst.stdout).strip()}")
        return 1

    # 5. Verify in a fresh subprocess outside the repo
    verify_code = (
        "import importlib.metadata as m, json, shopkit; "
        "print(json.dumps({"
        "'meta_version': m.version('shopkit'), "
        "'mod_version': getattr(shopkit, '__version__', None), "
        "'file': getattr(shopkit, '__file__', '')"
        "}))"
    )
    res_ver = run([py, "-c", verify_code], cwd=cwd_outside, env=proc_env)
    if res_ver.returncode != 0:
        print(f"[ERROR] Verification failed: {(res_ver.stderr or res_ver.stdout).strip()}")
        return 1

    try:
        info = json.loads(res_ver.stdout.strip().splitlines()[-1])
    except Exception as exc:
        print(f"[ERROR] Could not parse verification output: {exc} | raw={res_ver.stdout!r}")
        return 1

    meta_ver = info.get("meta_version")
    mod_ver = info.get("mod_version")
    mod_file = info.get("file") or ""
    if meta_ver != version or (mod_ver is not None and mod_ver != version):
        print(f"[ERROR] Version mismatch: expected={version}, found metadata={meta_ver}, __version__={mod_ver}")
        return 1

    if not mod_file or not _is_inside_site_packages(Path(mod_file), site_packages):
        print(f"[ERROR] shopkit.__file__ is not inside target site-packages: {mod_file} (expected under {site_packages})")
        return 1

    print(f"RESET OK: shopkit {version} at {mod_file}")

    # 6. Copy to --copy-to if provided
    if copy_dest is not None:
        if copy_dest.exists():
            shutil.rmtree(copy_dest)
        shutil.copytree(root / "demo" / "storefront", copy_dest)
        print(f"[OK] Copied demo/storefront to {copy_dest}")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Reset demo/storefront and install a clean ShopKit version.")
    parser.add_argument("--version", required=True, choices=sorted(VERSION_FOLDERS.keys()), help="Target shopkit version")
    parser.add_argument("--python", default=None, help="Path to target python executable (default: sys.executable)")
    parser.add_argument("--copy-to", dest="copy_to", default=None, help="Optional destination to recreate a clean copy of demo/storefront")
    parser.add_argument("--yes", action="store_true", help="Proceed even if demo/storefront has uncommitted changes")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be done without changing anything")
    args = parser.parse_args()
    return run_reset(
        args.version,
        python_exe=args.python,
        copy_to=args.copy_to,
        yes=args.yes,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
