"""Automated 3-Act SafeDep Demo Runner.

Usage:
    python demo/run_demo.py --python PATH [--work PATH] [--ask]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Optional

REPO_ROOT = Path(__file__).resolve().parent.parent


def _default_runner(cmd: list[str], capture: bool = True) -> Any:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    if capture:
        return subprocess.run(
            cmd,
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    return subprocess.run(cmd, cwd=str(REPO_ROOT), env=env, check=False)


def _check_result(label: str, ok: bool, res: Any) -> bool:
    status = "PASS" if ok else "FAIL"
    print(f"[{status}] {label}")
    if not ok:
        out = (getattr(res, "stdout", "") or "") + "\n" + (getattr(res, "stderr", "") or "")
        if out.strip():
            print(out.strip())
    return ok


def run_demo(
    python_exe: str,
    *,
    work_dir: Optional[Path | str] = None,
    ask: bool = False,
    compact: bool = False,
    runner: Optional[Callable] = None,
) -> int:
    run = runner or _default_runner
    target_py = str(python_exe)
    work = Path(work_dir) if work_dir is not None else (REPO_ROOT.parent / "demo_work")
    client_app = work / "app"
    tests_dir = work / "tests"
    reset_script = str(REPO_ROOT / "demo" / "reset.py")
    health_script = str(REPO_ROOT / "demo" / "tools" / "health_check.py")
    main_script = str(REPO_ROOT / "main.py")
    saved_ans = str(REPO_ROOT / "demo" / "saved_answers" / "legacy_discount.py")

    v1_pkg = str(REPO_ROOT / "demo" / "shopkit_v1" / "shopkit")
    v2_1_dir = str(REPO_ROOT / "demo" / "shopkit_v2_1")
    v2_1_pkg = str(REPO_ROOT / "demo" / "shopkit_v2_1" / "shopkit")
    v2_1_1_dir = str(REPO_ROOT / "demo" / "shopkit_v2_1_1")
    v2_1_1_pkg = str(REPO_ROOT / "demo" / "shopkit_v2_1_1" / "shopkit")

    yes_args = [] if ask else ["--yes"]
    compact_args = ["--compact"] if compact else []
    capture_sd = not ask

    try:
        # Start: reset.py --version 1.0.0 --copy-to WORK
        r = run([sys.executable, reset_script, "--python", target_py, "--version", "1.0.0", "--copy-to", str(work)], True)
        if not _check_result("Start: reset to 1.0.0 and copy storefront", r.returncode == 0, r):
            return 1

        # Start check: health + tests pass
        r = run([sys.executable, health_script, "--python", target_py, "--project", str(work), "--tests", str(tests_dir)], True)
        ok = r.returncode == 0 and "HEALTHY" in (r.stdout or "")
        if not _check_result("Start check: health + tests pass on 1.0.0", ok, r):
            return 1

        # Act 1: install 2.1.0 -> health FAILS with timeout error
        r = run([target_py, "-m", "pip", "install", "--no-deps", "--no-build-isolation", v2_1_dir], True)
        if not _check_result("Act 1: install shopkit 2.1.0", r.returncode == 0, r):
            return 1

        r = run([sys.executable, health_script, "--python", target_py, "--project", str(work)], True)
        out = (r.stdout or "") + (r.stderr or "")
        ok = r.returncode != 0 and "timeout" in out.lower()
        if not _check_result("Act 1: health fails with timeout error", ok, r):
            return 1

        # Act 1: pre-repair 1.0.0 -> 2.1.0
        r = run(
            [sys.executable, main_script, "pre-repair", v1_pkg, v2_1_pkg, "--client", str(client_app), "--action", "apply_only", "--project-root", str(work), "--python", target_py] + yes_args + compact_args,
            capture_sd,
        )
        if not _check_result("Act 1: pre-repair 1.0.0 -> 2.1.0", r.returncode == 0, r):
            return 1

        r = run([sys.executable, health_script, "--python", target_py, "--project", str(work), "--tests", str(tests_dir)], True)
        ok = r.returncode == 0 and "HEALTHY" in (r.stdout or "")
        if not _check_result("Act 1: health + tests pass after pre-repair", ok, r):
            return 1

        # Act 2: pre-repair --skip-removed, install 2.1.1, routes OK and promo fails with AttributeError
        r = run(
            [sys.executable, main_script, "pre-repair", v2_1_pkg, v2_1_1_pkg, "--client", str(client_app), "--action", "apply_only", "--project-root", str(work), "--python", target_py, "--skip-removed"] + yes_args + compact_args,
            capture_sd,
        )
        if not _check_result("Act 2: pre-repair --skip-removed 2.1.0 -> 2.1.1", r.returncode == 0, r):
            return 1

        r = run([target_py, "-m", "pip", "install", "--no-deps", "--no-build-isolation", v2_1_1_dir], True)
        if not _check_result("Act 2: install shopkit 2.1.1", r.returncode == 0, r):
            return 1

        r = run([sys.executable, health_script, "--python", target_py, "--project", str(work)], True)
        out = (r.stdout or "") + (r.stderr or "")
        ok = r.returncode != 0 and ("legacy_discount" in out or "AttributeError" in out)
        if not _check_result("Act 2: health shows legacy_discount AttributeError", ok, r):
            return 1

        # Act 2: pre-repair --only-removed --saved-answer
        r = run(
            [sys.executable, main_script, "pre-repair", v2_1_pkg, v2_1_1_pkg, "--client", str(client_app), "--action", "apply_only", "--project-root", str(work), "--python", target_py, "--only-removed", "--saved-answer", saved_ans] + yes_args + compact_args,
            capture_sd,
        )
        if not _check_result("Act 2: pre-repair --only-removed 2.1.0 -> 2.1.1", r.returncode == 0, r):
            return 1

        r = run([sys.executable, health_script, "--python", target_py, "--project", str(work), "--tests", str(tests_dir)], True)
        out = (r.stdout or "") + (r.stderr or "")
        ok = "STARTUP OK" in out and "1 failed" in out
        if not _check_result("Act 2: startup OK and only SAVE10 test fails", ok, r):
            return 1

        # Act 3: post-repair -> all tests pass
        r = run(
            [sys.executable, main_script, "post-repair", "--test-target", str(tests_dir / "test_storefront.py"), "--client", str(client_app), "--python", target_py] + yes_args + compact_args,
            capture_sd,
        )
        if not _check_result("Act 3: post-repair", r.returncode == 0, r):
            return 1

        r = run([sys.executable, health_script, "--python", target_py, "--project", str(work), "--tests", str(tests_dir)], True)
        ok = r.returncode == 0 and "HEALTHY" in (r.stdout or "")
        if not _check_result("Act 3: health + all tests pass", ok, r):
            return 1

        return 0
    finally:
        # Always reset the target venv back to 1.0.0
        run([sys.executable, reset_script, "--python", target_py, "--version", "1.0.0"], True)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the 3-act SafeDep demo.")
    parser.add_argument("--python", required=True, help="Target venv python executable")
    parser.add_argument("--work", default=None, help="Working copy directory (default: ../demo_work)")
    parser.add_argument("--ask", action="store_true", help="Prompt interactively instead of passing --yes")
    parser.add_argument("--compact", action="store_true", help="Pass --compact to pre-repair and post-repair")
    args = parser.parse_args()
    return run_demo(args.python, work_dir=args.work, ask=args.ask, compact=args.compact)


if __name__ == "__main__":
    raise SystemExit(main())
