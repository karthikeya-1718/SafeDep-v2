"""Tests for demo/run_demo.py (uses fake command runner, no real installs or AI)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace


def _load_runner():
    p = Path(__file__).resolve().parent.parent / "demo" / "run_demo.py"
    spec = importlib.util.spec_from_file_location("demo_run_demo_mod", p)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def _make_fake_runner(fail_on: str | None = None):
    calls: list[tuple[list[str], bool]] = []
    health_idx = 0

    def runner(cmd: list[str], capture: bool = True):
        nonlocal health_idx
        calls.append((list(cmd), capture))
        joined = " ".join(cmd)
        if fail_on and fail_on in joined:
            return SimpleNamespace(returncode=1, stdout="boom stdout", stderr="boom stderr")
        if "health_check.py" in joined:
            health_idx += 1
            if health_idx == 1:
                return SimpleNamespace(returncode=0, stdout="RESULT: HEALTHY\nTESTS: 15 passed, 0 failed", stderr="")
            if health_idx == 2:
                return SimpleNamespace(returncode=1, stdout="TypeError: execute_query() got an unexpected keyword argument 'timeout'", stderr="")
            if health_idx == 3:
                return SimpleNamespace(returncode=0, stdout="RESULT: HEALTHY\nTESTS: 15 passed, 0 failed", stderr="")
            if health_idx == 4:
                return SimpleNamespace(returncode=1, stdout="AttributeError: module 'shopkit' has no attribute 'legacy_discount'", stderr="")
            if health_idx == 5:
                return SimpleNamespace(returncode=1, stdout="[STATUS] APPLICATION STARTUP OK\nTESTS: 14 passed, 1 failed", stderr="")
            if health_idx == 6:
                return SimpleNamespace(returncode=0, stdout="RESULT: HEALTHY\nTESTS: 15 passed, 0 failed", stderr="")
        return SimpleNamespace(returncode=0, stdout="OK", stderr="")

    return runner, calls


def test_run_demo_full_pass_and_final_reset(tmp_path: Path):
    mod = _load_runner()
    target_py = str(tmp_path / "venv_python.exe")
    work_dir = tmp_path / "work"
    runner, calls = _make_fake_runner()

    rc = mod.run_demo(python_exe=target_py, work_dir=work_dir, ask=False, runner=runner)
    assert rc == 0

    # SafeDep commands run with sys.executable and include --yes
    safedep_calls = [(c, cap) for c, cap in calls if "main.py" in " ".join(c)]
    assert len(safedep_calls) == 4
    for c, cap in safedep_calls:
        assert c[0] == sys.executable
        assert "--yes" in c
        assert cap is True

    # Always finishes by resetting --python venv to 1.0.0
    last_cmd = calls[-1][0]
    assert "reset.py" in " ".join(last_cmd)
    assert "1.0.0" in last_cmd
    assert target_py in last_cmd


def test_run_demo_ask_omits_yes_and_does_not_capture(tmp_path: Path):
    mod = _load_runner()
    target_py = str(tmp_path / "venv_python.exe")
    runner, calls = _make_fake_runner()

    rc = mod.run_demo(python_exe=target_py, work_dir=tmp_path / "work", ask=True, runner=runner)
    assert rc == 0
    safedep_calls = [(c, cap) for c, cap in calls if "main.py" in " ".join(c)]
    assert len(safedep_calls) == 4
    for c, cap in safedep_calls:
        assert "--yes" not in c
        assert cap is False


def test_run_demo_stops_on_first_fail_and_still_resets(tmp_path: Path, capsys):
    mod = _load_runner()
    target_py = str(tmp_path / "venv_python.exe")
    runner, calls = _make_fake_runner(fail_on="pre-repair")

    rc = mod.run_demo(python_exe=target_py, work_dir=tmp_path / "work", ask=False, runner=runner)
    assert rc != 0
    out = capsys.readouterr().out
    assert "FAIL" in out
    assert "boom" in out
    # Still resets to 1.0.0 at the end
    last_cmd = calls[-1][0]
    assert "reset.py" in " ".join(last_cmd)
    assert "1.0.0" in last_cmd
    # Stopped before post-repair
    assert not any("post-repair" in " ".join(c) for c, _ in calls)
