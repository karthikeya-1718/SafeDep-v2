"""Subprocess-based differential behavioral labeler for Python functions."""

from __future__ import annotations

import json
import subprocess
import sys
from typing import Any

# Executed in an isolated subprocess (`python -I -c ...`).
# Reads JSON payload from stdin, writes JSON result to stdout.
_RUNNER_CODE = r"""
import copy
import json
import math
import sys

TYPE_TAG = "__safedep_type__"

def decode(obj):
    if isinstance(obj, dict):
        if TYPE_TAG in obj and set(obj.keys()) == {TYPE_TAG, "value"}:
            t = obj[TYPE_TAG]
            v = obj["value"]
            if t == "tuple":
                return tuple(decode(x) for x in v)
            if t == "set":
                return {decode(x) for x in v}
            if t == "frozenset":
                return frozenset(decode(x) for x in v)
            if t == "bytes":
                return v.encode("latin1")
            if t == "float":
                return float(v)
        return {decode(k): decode(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [decode(x) for x in obj]
    return obj

def canon(v):
    if v is None:
        return ["None", None]
    t = type(v)
    if t is bool:
        return ["bool", v]
    if t is int:
        return ["int", repr(v)]
    if t is float:
        if math.isnan(v):
            return ["float", "nan"]
        if math.isinf(v):
            return ["float", "inf" if v > 0 else "-inf"]
        if v == 0.0:
            v = 0.0
        return ["float", repr(v)]
    if t is complex:
        return ["complex", repr(v)]
    if t is str:
        return ["str", v]
    if t is bytes:
        return ["bytes", v.decode("latin1")]
    if t is list:
        return ["list", [canon(x) for x in v]]
    if t is tuple:
        return ["tuple", [canon(x) for x in v]]
    if t is set:
        items = [canon(x) for x in v]
        items.sort(key=lambda x: json.dumps(x, sort_keys=True))
        return ["set", items]
    if t is frozenset:
        items = [canon(x) for x in v]
        items.sort(key=lambda x: json.dumps(x, sort_keys=True))
        return ["frozenset", items]
    if t is dict:
        items = [[canon(k), canon(val)] for k, val in v.items()]
        items.sort(key=lambda kv: json.dumps(kv, sort_keys=True))
        return ["dict", items]
    if isinstance(v, (list, tuple, dict, set, frozenset)):
        # Subclasses keep their exact type name.
        return [f"{t.__module__}.{t.__qualname__}", canon(
            list(v) if isinstance(v, list) else
            tuple(v) if isinstance(v, tuple) else
            dict(v) if isinstance(v, dict) else
            set(v) if isinstance(v, set) else
            frozenset(v)
        )]
    return [f"{t.__module__}.{t.__qualname__}", repr(v)]

payload = json.loads(sys.stdin.read())
src = payload["src"]
func_name = payload["func_name"]
inputs = payload["inputs"]

ns = {}
try:
    exec(compile(src, "<safedep-label>", "exec"), ns)
    func = ns[func_name]
except Exception as exc:
    print(json.dumps({"load_error": f"{type(exc).__name__}: {exc}"}))
    sys.exit(0)

results = []
for spec in inputs:
    args = copy.deepcopy(decode(spec.get("args", [])))
    kwargs = copy.deepcopy(decode(spec.get("kwargs", {})))
    try:
        ret = func(*args, **kwargs)
        results.append({
            "status": "ok",
            "ret": canon(ret),
            "args_after": canon(list(args)),
            "kwargs_after": canon(kwargs),
        })
    except Exception as exc:
        results.append({
            "status": "exc",
            "exc_type": type(exc).__name__,
            "args_after": canon(list(args)),
            "kwargs_after": canon(kwargs),
        })

print(json.dumps({"results": results}))
"""

_TYPE_TAG = "__safedep_type__"


def _encode_value(obj: Any) -> Any:
    if isinstance(obj, tuple):
        return {_TYPE_TAG: "tuple", "value": [_encode_value(x) for x in obj]}
    if isinstance(obj, set):
        return {_TYPE_TAG: "set", "value": [_encode_value(x) for x in obj]}
    if isinstance(obj, frozenset):
        return {_TYPE_TAG: "frozenset", "value": [_encode_value(x) for x in obj]}
    if isinstance(obj, bytes):
        return {_TYPE_TAG: "bytes", "value": obj.decode("latin1")}
    if isinstance(obj, float) and (obj != obj or obj in (float("inf"), float("-inf"))):
        return {_TYPE_TAG: "float", "value": repr(obj)}
    if isinstance(obj, dict):
        return {k: _encode_value(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_encode_value(x) for x in obj]
    return obj


def _normalize_inputs(inputs: list[Any]) -> list[dict[str, Any]]:
    norm: list[dict[str, Any]] = []
    for item in inputs:
        if isinstance(item, dict) and ("args" in item or "kwargs" in item):
            norm.append(
                {
                    "args": _encode_value(list(item.get("args", []))),
                    "kwargs": _encode_value(dict(item.get("kwargs", {}))),
                }
            )
        elif isinstance(item, (list, tuple)):
            norm.append({"args": _encode_value(list(item)), "kwargs": {}})
        else:
            norm.append({"args": [_encode_value(item)], "kwargs": {}})
    return norm


def _run_version(
    src: str,
    func_name: str,
    norm_inputs: list[dict[str, Any]],
    timeout: float,
) -> dict[str, Any]:
    payload = json.dumps(
        {"src": src, "func_name": func_name, "inputs": norm_inputs}
    )
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", _RUNNER_CODE],
            input=payload,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {"timeout": True}
    if proc.returncode != 0:
        return {"crash": f"exit {proc.returncode}: {(proc.stderr or '').strip()[:200]}"}
    try:
        return json.loads(proc.stdout)
    except Exception as exc:
        return {"crash": f"bad output: {exc}"}


def label_pair(
    old_src: str,
    new_src: str,
    func_name: str,
    inputs: list[Any],
    timeout: float = 5.0,
) -> dict[str, Any] | None:
    """Run old_src and new_src on inputs in isolated subprocesses and compare behavior.

    Returns None (skip) if the old version never returns normally on any input.
    Otherwise returns a dict with `changed` (0 or 1), `n_inputs`, `n_old_ok`,
    `n_diff`, and `reason`.
    """
    if not inputs:
        return None
    norm_inputs = _normalize_inputs(inputs)

    old_out = _run_version(old_src, func_name, norm_inputs, timeout)
    if "results" not in old_out:
        return None
    old_results = old_out["results"]
    n_old_ok = sum(1 for r in old_results if r.get("status") == "ok")
    if n_old_ok == 0:
        return None

    new_out = _run_version(new_src, func_name, norm_inputs, timeout)
    if "timeout" in new_out:
        return {
            "changed": 1,
            "n_inputs": len(norm_inputs),
            "n_old_ok": n_old_ok,
            "n_diff": len(norm_inputs),
            "reason": "new_timeout",
        }
    if "crash" in new_out or "load_error" in new_out:
        return {
            "changed": 1,
            "n_inputs": len(norm_inputs),
            "n_old_ok": n_old_ok,
            "n_diff": len(norm_inputs),
            "reason": new_out.get("load_error") or new_out.get("crash") or "new_error",
        }

    new_results = new_out["results"]
    if len(new_results) != len(old_results):
        return {
            "changed": 1,
            "n_inputs": len(norm_inputs),
            "n_old_ok": n_old_ok,
            "n_diff": len(norm_inputs),
            "reason": "result_count_mismatch",
        }

    n_diff = 0
    first_reason = "same"
    for r_old, r_new in zip(old_results, new_results):
        if r_old["status"] != r_new["status"]:
            n_diff += 1
            if first_reason == "same":
                first_reason = "status_mismatch"
        elif r_old["status"] == "ok" and r_old["ret"] != r_new["ret"]:
            n_diff += 1
            if first_reason == "same":
                first_reason = "return_mismatch"
        elif r_old["status"] == "exc" and r_old["exc_type"] != r_new["exc_type"]:
            n_diff += 1
            if first_reason == "same":
                first_reason = "exc_type_mismatch"
        elif r_old["args_after"] != r_new["args_after"] or r_old["kwargs_after"] != r_new["kwargs_after"]:
            n_diff += 1
            if first_reason == "same":
                first_reason = "mutated_arg_mismatch"

    return {
        "changed": int(n_diff > 0),
        "n_inputs": len(norm_inputs),
        "n_old_ok": n_old_ok,
        "n_diff": n_diff,
        "reason": first_reason,
    }
