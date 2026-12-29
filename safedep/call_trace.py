"""Pytest plugin for tracing client-to-library calls on failing tests."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any


class _CallTracer:
    def __init__(self, client_root: Path, out_path: Path) -> None:
        self.client_root = str(client_root.resolve()).lower()
        self.out_path = out_path
        self.current_calls: list[dict[str, Any]] = []
        self.failed_traces: dict[str, list[dict[str, Any]]] = {}
        self._active_frames: dict[int, tuple[str, int, str, str]] = {}

    def _is_client_file(self, filename: str) -> bool:
        if not filename or filename.startswith("<"):
            return False
        try:
            return str(Path(filename).resolve()).lower().startswith(self.client_root)
        except Exception:
            return False

    def profiler(self, frame, event: str, arg: Any) -> None:
        if event == "call":
            caller = frame.f_back
            if caller is None:
                return
            caller_file = caller.f_code.co_filename
            callee_file = frame.f_code.co_filename
            if self._is_client_file(caller_file) and not self._is_client_file(callee_file):
                self._active_frames[id(frame)] = (
                    str(Path(caller_file).resolve()),
                    caller.f_lineno,
                    frame.f_code.co_name,
                    str(Path(callee_file).resolve()) if callee_file and not callee_file.startswith("<") else "",
                )
        elif event == "return":
            info = self._active_frames.pop(id(frame), None)
            if info is not None:
                cfile, cline, callee, c_callee_file = info
                self.current_calls.append(
                    {
                        "file_path": cfile,
                        "line_number": cline,
                        "callee_name": callee,
                        "callee_file": c_callee_file,
                        "return_type": type(arg).__name__,
                    }
                )


_TRACER: _CallTracer | None = None


def pytest_configure(config) -> None:
    global _TRACER
    client_env = os.environ.get("SAFEDEP_TRACE_CLIENT", "")
    out_env = os.environ.get("SAFEDEP_TRACE_OUT", "")
    if client_env and out_env:
        _TRACER = _CallTracer(Path(client_env), Path(out_env))


def pytest_runtest_call(item) -> None:
    if _TRACER is None:
        return
    _TRACER.current_calls = []
    _TRACER._active_frames.clear()
    sys.setprofile(_TRACER.profiler)


def pytest_runtest_makereport(item, call) -> None:
    if _TRACER is None or call.when != "call":
        return
    sys.setprofile(None)
    if call.excinfo is not None:
        _TRACER.failed_traces[item.nodeid] = list(_TRACER.current_calls)


def pytest_sessionfinish(session, exitstatus) -> None:
    if _TRACER is None:
        return
    _TRACER.out_path.parent.mkdir(parents=True, exist_ok=True)
    _TRACER.out_path.write_text(
        json.dumps(_TRACER.failed_traces, indent=2),
        encoding="utf-8",
    )
