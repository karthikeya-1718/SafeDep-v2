"""Tests for safedep.call_trace pytest plugin."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path


def test_call_trace_records_failing_test_calls(tmp_path: Path):
    """call_trace plugin records client -> library calls with int/float return types for failing tests."""
    lib_dir = tmp_path / "fakelib"
    lib_dir.mkdir()
    (lib_dir / "__init__.py").write_text(
        "def compute(x: float) -> float:\n    return x * 1.0\n",
        encoding="utf-8",
    )

    client_dir = tmp_path / "client"
    client_dir.mkdir()
    (client_dir / "__init__.py").write_text("", encoding="utf-8")
    (client_dir / "svc.py").write_text(
        "from fakelib import compute\n\ndef calc(v: float) -> float:\n    return compute(v)\n",
        encoding="utf-8",
    )

    test_file = tmp_path / "test_app.py"
    test_file.write_text(
        "from client.svc import calc\n\ndef test_fail():\n    assert calc(10.0) == 12.0\n",
        encoding="utf-8",
    )

    trace_out = tmp_path / "trace.json"
    repo_root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([str(tmp_path), str(repo_root), env.get("PYTHONPATH", "")])
    env["SAFEDEP_TRACE_CLIENT"] = str(client_dir)
    env["SAFEDEP_TRACE_OUT"] = str(trace_out)

    subprocess.run(
        [sys.executable, "-m", "pytest", "-p", "safedep.call_trace", str(test_file), "-q"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )

    assert trace_out.is_file()
    data = json.loads(trace_out.read_text(encoding="utf-8"))
    assert len(data) >= 1
    calls = []
    for entries in data.values():
        calls.extend(entries)
    assert any(c["callee_name"] == "compute" and c["return_type"] == "float" for c in calls)
