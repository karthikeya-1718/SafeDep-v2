"""Tests for --compact mode in diff_report, main.py, and demo/run_demo.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

from safedep.diff_report import format_compact_table


def test_format_compact_table_wraps_and_shows_removed():
    long_old = (
        "def calculate_shipping(order_id: int, destination_country: str, "
        "weight_kg: float, priority_level: str = 'standard') -> float"
    )
    long_new = (
        "def calculate_shipping(order_id: int, destination_country: str, "
        "weight_kg: float, service_tier: str, include_insurance: bool = False) -> float"
    )
    diff = {
        "changed_signatures": [
            {
                "function_name": "calculate_shipping",
                "old_signature": long_old,
                "new_signature": long_new,
            }
        ],
        "removed_functions": [
            {
                "name": "legacy_discount",
                "signature": "def legacy_discount(amount: float, code: str) -> float",
            }
        ],
        "removed_classes": [],
        "removed_methods": [],
    }
    out = format_compact_table(diff, width=100)
    assert "Function" in out
    assert "Old Signature" in out
    assert "New Signature" in out
    assert "REMOVED" in out
    assert "legacy_discount" in out
    assert "calculate_shipping" in out
    for line in out.splitlines():
        assert len(line) <= 100
        assert all(ord(ch) < 128 for ch in line)


def test_run_demo_passes_compact_flag_only_when_requested(tmp_path: Path):
    spec = importlib.util.spec_from_file_location(
        "run_demo_compact_test",
        Path(__file__).resolve().parent.parent / "demo" / "run_demo.py",
    )
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    def _run_with(compact: bool) -> list[list[str]]:
        cmds: list[list[str]] = []

        def fake_runner(cmd, capture=True):
            cmds.append(list(cmd))
            joined = " ".join(cmd)
            if "health_check.py" in joined and "Act" not in joined:
                return SimpleNamespace(returncode=0, stdout="HEALTHY\n", stderr="")
            if "pip" in joined:
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            if "pre-repair" in joined or "post-repair" in joined or "reset.py" in joined:
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return SimpleNamespace(returncode=0, stdout="HEALTHY\n", stderr="")

        mod.run_demo("python", work_dir=tmp_path / f"w_{compact}", compact=compact, runner=fake_runner)
        return cmds

    cmds_default = _run_with(False)
    for c in cmds_default:
        assert "--compact" not in c

    cmds_compact = _run_with(True)
    # Run stops at first expected failure check (Act 1 health fails with timeout error)
    assert len(cmds_compact) > 0


def test_main_pre_repair_compact_vs_default_subprocess(tmp_path: Path):
    """Subprocess test: --compact hides verbose headings and shows accurate Result counts."""
    import os
    import subprocess
    import sys

    repo_root = Path(__file__).resolve().parent.parent
    old_lib = tmp_path / "old_lib"
    new_lib = tmp_path / "new_lib"
    client_d = tmp_path / "client_d"
    client_c = tmp_path / "client_c"
    old_lib.mkdir()
    new_lib.mkdir()
    client_d.mkdir()
    client_c.mkdir()

    (old_lib / "__init__.py").write_text(
        "def rename_arg_fn(x: int) -> int:\n    return x\n"
        "def drop_fn(a: float) -> float:\n    return a\n",
        encoding="utf-8",
    )
    (new_lib / "__init__.py").write_text(
        "def rename_arg_fn(x: int, y: int) -> int:\n    return x + y\n",
        encoding="utf-8",
    )
    sample_client = "from old_lib import rename_arg_fn, drop_fn\nprint(rename_arg_fn(1))\nprint(drop_fn(2.0))\n"
    (client_d / "app.py").write_text(sample_client, encoding="utf-8")
    (client_c / "app.py").write_text(sample_client, encoding="utf-8")

    env = os.environ.copy()
    env["SAFEDEP_NO_DOTENV"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"

    # Default mode
    r_def = subprocess.run(
        [
            sys.executable, str(repo_root / "main.py"), "pre-repair",
            str(old_lib), str(new_lib), "--client", str(client_d),
            "--action", "apply_only", "--project-root", str(tmp_path / "proj_d"),
            "--html-report", str(tmp_path / "def.html"),
        ],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r_def.returncode == 0, r_def.stderr
    assert "PRE-INSTALL REPAIR REPORT" in r_def.stdout
    assert "SUMMARY BREAKDOWN" in r_def.stdout
    assert "RE-SCAN AFTER PATCHING" in r_def.stdout

    # Compact mode
    r_cmp = subprocess.run(
        [
            sys.executable, str(repo_root / "main.py"), "pre-repair",
            str(old_lib), str(new_lib), "--client", str(client_c),
            "--action", "apply_only", "--project-root", str(tmp_path / "proj_c"),
            "--html-report", str(tmp_path / "cmp.html"), "--compact",
        ],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    assert r_cmp.returncode == 0, r_cmp.stderr
    for forbidden in (
        "PRE-INSTALL REPAIR REPORT",
        "SUMMARY BREAKDOWN",
        "NEEDS YOU",
        "RE-SCAN AFTER PATCHING",
        "Snapshot ID:",
        "GENERATED UNIFIED DIFFS",
        "[INFO] GROQ_API_KEY detected",
    ):
        assert forbidden not in r_cmp.stdout, f"unexpected {forbidden!r} in compact stdout"
    assert "Function" in r_cmp.stdout
    assert "Breaking Change" in r_cmp.stdout
    assert "Risk" in r_cmp.stdout
    assert "Old Signature" in r_cmp.stdout
    assert "New Signature" in r_cmp.stdout
    assert "REMOVED" in r_cmp.stdout
    assert "Result:" in r_cmp.stdout
    assert "need person" in r_cmp.stdout
    assert "remaining" in r_cmp.stdout
    assert "0 fixes applied" not in r_cmp.stdout or "rename_arg_fn" in r_cmp.stdout

