"""SafeDep Restorer Module.

Archives the old library source under <project_root>/.safedep/libs/<name>/<version>/
and restores self-contained removed functions into <client>/_safedep_restored.py.
"""

from __future__ import annotations

import ast
import builtins
import os
import shutil
from pathlib import Path
from typing import Optional, Union

_BUILTIN_NAMES = set(dir(builtins))


def detect_library_version(lib_path: Union[str, Path]) -> str:
    """Detect __version__ from a library file or package directory."""
    p = Path(lib_path)
    init_file = p / "__init__.py" if p.is_dir() else p
    if not init_file.is_file():
        return "unknown"
    try:
        tree = ast.parse(init_file.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.Assign):
                for tgt in node.targets:
                    if isinstance(tgt, ast.Name) and tgt.id == "__version__":
                        val = ast.literal_eval(node.value)
                        if isinstance(val, str) and val.strip():
                            return val.strip()
    except Exception:
        pass
    return "unknown"


def archive_old_library(
    project_root: Union[str, Path],
    old_path: Union[str, Path],
    library_name: str,
) -> Path:
    """Copy old library source into <project_root>/.safedep/libs/<name>/<version>/."""
    root = Path(project_root).resolve()
    old_p = Path(old_path).resolve()
    ver = detect_library_version(old_p)
    dest = root / ".safedep" / "libs" / library_name / ver
    if dest.exists():
        shutil.rmtree(dest)
    if old_p.is_dir():
        shutil.copytree(old_p, dest)
    else:
        dest.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old_p, dest / old_p.name)
    return dest


def record_upgrade_manifest(
    project_root: Union[str, Path],
    library_name: str,
    from_version: str,
    to_version: str,
) -> Path:
    """Append an upgrade entry (from_version -> to_version) to .safedep/libs/manifest.json."""
    import json

    root = Path(project_root).resolve()
    manifest_path = root / ".safedep" / "libs" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    entries: list[dict[str, str]] = []
    if manifest_path.is_file():
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                entries = data
        except Exception:
            entries = []
    entries.append(
        {
            "library": library_name,
            "from_version": from_version,
            "to_version": to_version,
        }
    )
    manifest_path.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return manifest_path


def get_latest_from_dir(project_root: Union[str, Path]) -> Optional[tuple[str, str, Path]]:
    """Return (library_name, from_version, archive_dir) for the latest manifest entry, or None."""
    import json

    root = Path(project_root).resolve()
    manifest_path = root / ".safedep" / "libs" / "manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        entries = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(entries, list) or not entries:
        return None
    latest = entries[-1]
    lib = latest.get("library", "")
    from_ver = latest.get("from_version", "")
    if not lib or not from_ver:
        return None
    arch_dir = root / ".safedep" / "libs" / lib / from_ver
    return lib, from_ver, arch_dir


def _collect_local_names(func_node: ast.FunctionDef | ast.AsyncFunctionDef) -> set[str]:
    names: set[str] = set()
    args = func_node.args
    for a in list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs):
        names.add(a.arg)
    if args.vararg:
        names.add(args.vararg.arg)
    if args.kwarg:
        names.add(args.kwarg.arg)
    for node in ast.walk(func_node):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            names.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
    return names


def extract_self_contained_function(
    old_path: Union[str, Path],
    func_name: str,
) -> Optional[str]:
    """Extract func_name if it depends only on builtins, params, and literal module constants."""
    p = Path(old_path)
    py_files = sorted(p.rglob("*.py")) if p.is_dir() else [p]
    for f in py_files:
        if not f.is_file():
            continue
        try:
            src = f.read_text(encoding="utf-8")
            tree = ast.parse(src)
        except Exception:
            continue

        # Collect literal module-level constants
        constants: dict[str, str] = {}
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
                try:
                    ast.literal_eval(node.value)
                    seg = ast.get_source_segment(src, node)
                    if seg:
                        constants[node.targets[0].id] = seg
                except Exception:
                    pass
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
                try:
                    ast.literal_eval(node.value)
                    seg = ast.get_source_segment(src, node)
                    if seg:
                        constants[node.target.id] = seg
                except Exception:
                    pass

        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                local_names = _collect_local_names(node)
                needed_constants: list[str] = []
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Name) and isinstance(sub.ctx, ast.Load):
                        nm = sub.id
                        if nm in local_names or nm in _BUILTIN_NAMES:
                            continue
                        if nm in constants:
                            if nm not in needed_constants:
                                needed_constants.append(nm)
                        else:
                            return None
                fn_src = ast.get_source_segment(src, node)
                if not fn_src:
                    return None
                parts = [constants[c] for c in needed_constants]
                parts.append(fn_src)
                return "\n\n".join(parts) + "\n"
    return None


def rewrite_from_import_bytes(
    src_bytes: bytes,
    lib_name: str,
    func_name: str,
    restored_module: str,
) -> tuple[bytes, bool]:
    """Rewrite `from <lib_name> import ... <func_name> ...` preserving line endings and other names."""
    eol = b"\r\n" if b"\r\n" in src_bytes else b"\n"
    src_text = src_bytes.decode("utf-8")
    try:
        tree = ast.parse(src_text)
    except SyntaxError:
        return src_bytes, False

    lines = src_bytes.splitlines(keepends=True)
    changed = False

    # Process bottom-up so line indices stay valid
    for node in reversed(tree.body):
        if isinstance(node, ast.ImportFrom) and node.module == lib_name:
            kept: list[str] = []
            moved: list[str] = []
            for alias in node.names:
                rendered = f"{alias.name} as {alias.asname}" if alias.asname else alias.name
                if alias.name == func_name:
                    moved.append(rendered)
                else:
                    kept.append(rendered)
            if not moved:
                continue
            start_idx = node.lineno - 1
            end_idx = (node.end_lineno or node.lineno) - 1
            orig_first = lines[start_idx]
            indent = orig_first[: len(orig_first) - len(orig_first.lstrip())]
            new_lines: list[bytes] = []
            if kept:
                new_lines.append(indent + f"from {lib_name} import {', '.join(kept)}".encode("utf-8") + eol)
            new_lines.append(indent + f"from {restored_module} import {', '.join(moved)}".encode("utf-8") + eol)
            lines[start_idx : end_idx + 1] = new_lines
            changed = True

    return b"".join(lines), changed


def rewrite_attribute_calls_bytes(
    src_bytes: bytes,
    lib_name: str,
    func_name: str,
    restored_module: str,
) -> tuple[bytes, bool]:
    """Rewrite `<alias>.<func_name>(...)` for `import <lib_name>` / `import <lib_name> as <alias>`.

    Preserves CRLF line endings and keeps all other `<alias>.*` calls and imports intact.
    """
    src_text = src_bytes.decode("utf-8")
    try:
        tree = ast.parse(src_text)
    except SyntaxError:
        return src_bytes, False

    aliases: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == lib_name:
                    aliases.add(alias.asname or alias.name)
    if not aliases:
        return src_bytes, False

    # Collect attribute spans to replace: (start_line, start_col, end_line, end_col)
    spans: list[tuple[int, int, int, int]] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and node.attr == func_name
            and isinstance(node.value, ast.Name)
            and node.value.id in aliases
            and hasattr(node, "end_lineno")
            and hasattr(node, "end_col_offset")
        ):
            spans.append((node.lineno, node.col_offset, node.end_lineno, node.end_col_offset))
    if not spans:
        return src_bytes, False

    # Apply bottom-up byte-span edits
    lines = src_bytes.splitlines(keepends=True)
    line_starts: list[int] = []
    pos = 0
    for ln in lines:
        line_starts.append(pos)
        pos += len(ln)

    replacement = f"_safedep_restored.{func_name}".encode("utf-8")
    out_bytes = src_bytes
    for s_line, s_col, e_line, e_col in sorted(spans, key=lambda t: (-t[0], -t[1])):
        start_abs = line_starts[s_line - 1] + s_col
        end_abs = line_starts[e_line - 1] + e_col
        out_bytes = out_bytes[:start_abs] + replacement + out_bytes[end_abs:]

    # Ensure `_safedep_restored` is imported after docstring and __future__ imports
    eol = b"\r\n" if b"\r\n" in out_bytes else b"\n"
    if "." in restored_module:
        pkg, mod = restored_module.rsplit(".", 1)
        imp_line = f"from {pkg} import {mod}".encode("utf-8")
    else:
        imp_line = f"import {restored_module}".encode("utf-8")

    if imp_line not in out_bytes:
        insert_idx = 0
        try:
            _mod = ast.parse(out_bytes.decode("utf-8"))
            for _node in _mod.body:
                if (
                    isinstance(_node, ast.Expr)
                    and isinstance(_node.value, ast.Constant)
                    and isinstance(_node.value.value, str)
                    and _node is _mod.body[0]
                ) or (isinstance(_node, ast.ImportFrom) and _node.module == "__future__"):
                    insert_idx = _node.end_lineno or _node.lineno
                else:
                    break
        except SyntaxError:
            insert_idx = 0
        out_lines = out_bytes.splitlines(keepends=True)
        if insert_idx > 0 and insert_idx <= len(out_lines):
            if not out_lines[insert_idx - 1].endswith((b"\n", b"\r")):
                out_lines[insert_idx - 1] += eol
            out_lines.insert(insert_idx, imp_line + eol)
            out_bytes = b"".join(out_lines)
        else:
            out_bytes = imp_line + eol + out_bytes

    return out_bytes, True


def get_function_params_and_body(lib_path: Union[str, Path], func_name: str) -> Optional[tuple[list[str], str]]:
    """Return (positional_or_keyword_param_names, ast_dump_of_body) for func_name in lib_path."""
    p = Path(lib_path)
    py_files = sorted(p.rglob("*.py")) if p.is_dir() else [p]
    for f in py_files:
        if not f.is_file():
            continue
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == func_name:
                params = [a.arg for a in list(node.args.posonlyargs) + list(node.args.args)]
                body_dump = ast.dump(ast.Module(body=node.body, type_ignores=[]))
                return params, body_dump
    return None


def remap_call_to_restored(
    call_src: str,
    target_ref: str,
    old_params: list[str],
    new_params: list[str],
) -> Optional[str]:
    """Redirect call_src to target_ref, matching positional args by parameter name when reordered."""
    try:
        expr = ast.parse(call_src.strip(), mode="eval").body
    except SyntaxError:
        return None
    if not isinstance(expr, ast.Call):
        return None

    # If parameter order differs and call uses positional args, map by name using new_params
    if old_params != new_params and expr.args:
        if any(isinstance(a, ast.Starred) for a in expr.args):
            return None
        mapped: list[str] = []
        for idx, arg in enumerate(expr.args):
            if idx >= len(new_params):
                return None
            pname = new_params[idx]
            mapped.append(f"{pname}={ast.unparse(arg)}")
        for kw in expr.keywords:
            if kw.arg is None:
                mapped.append(f"**{ast.unparse(kw.value)}")
            else:
                mapped.append(f"{kw.arg}={ast.unparse(kw.value)}")
        return f"{target_ref}({', '.join(mapped)})"

    # Same order (or keyword-only): preserve argument source verbatim
    paren_idx = call_src.find("(")
    if paren_idx == -1:
        return None
    return f"{target_ref}{call_src[paren_idx:]}"


_FORBIDDEN_CALLS = {"eval", "exec", "open", "compile", "__import__", "getattr", "setattr", "delattr", "globals", "locals", "vars"}


def find_release_notes_mention(lib_path: Union[str, Path], func_name: str) -> Optional[str]:
    """Return RELEASE_NOTES.md text if present and mentioning func_name."""
    p = Path(lib_path)
    candidates = [p / "RELEASE_NOTES.md", p.parent / "RELEASE_NOTES.md"] if p.is_dir() else [p.parent / "RELEASE_NOTES.md"]
    for cand in candidates:
        if cand.is_file():
            try:
                text = cand.read_text(encoding="utf-8")
                if func_name in text:
                    return text.strip()
            except Exception:
                continue
    return None


def validate_generated_function(
    code: str,
    func_name: str,
    expected_args: list[str],
    sample_calls: Optional[list[tuple]] = None,
) -> tuple[bool, str]:
    """Validate a generated/saved replacement function for safety, signature, and float return."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return False, f"SyntaxError: {exc}"

    fn_nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if len(fn_nodes) != 1 or len(tree.body) != 1:
        return False, "Must define exactly one top-level function"
    fn = fn_nodes[0]
    if fn.name != func_name:
        return False, f"Expected function name '{func_name}', got '{fn.name}'"
    actual_args = [a.arg for a in list(fn.args.posonlyargs) + list(fn.args.args)]
    if actual_args != expected_args:
        return False, f"Expected args {expected_args}, got {actual_args}"

    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return False, "Imports are not allowed"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return False, f"Dunder attribute '{node.attr}' is not allowed"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FORBIDDEN_CALLS:
            return False, f"Forbidden call '{node.func.id}'"

    if not sample_calls:
        # Derive default sample inputs from parameter annotations / names
        ann_map: dict[str, object] = {}
        for a in list(fn.args.posonlyargs) + list(fn.args.args):
            ann = ast.unparse(a.annotation).lower() if a.annotation else ""
            if "str" in ann or "code" in a.arg.lower() or "name" in a.arg.lower():
                ann_map[a.arg] = "SAMPLE"
            else:
                ann_map[a.arg] = 100.0
        sample_calls = [tuple(ann_map[n] for n in expected_args)]

    ns: dict[str, object] = {}
    try:
        exec(
            compile(tree, "<safedep-validate>", "exec"),
            {"__builtins__": {k: getattr(builtins, k) for k in ("round", "float", "int", "str", "dict", "list", "len", "sum", "min", "max", "abs")}},
            ns,
        )
        func = ns[func_name]
        for args in sample_calls:
            val = func(*args)
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                return False, f"Expected float/int return, got {type(val).__name__}"
    except Exception as exc:
        return False, f"Sample call failed: {exc}"

    return True, "OK"


def generate_function_with_llm(
    old_source: str,
    release_note: str,
    func_name: str,
    api_key: Optional[str] = None,
) -> Optional[str]:
    """Ask the configured LLM (temperature=0) to rewrite func_name using old_source + release_note."""
    from .patcher import PROVIDERS, build_llm_headers, get_active_provider

    provider, key = get_active_provider(api_key)
    if not provider or not key:
        print(f"[INFO] Live AI skipped for '{func_name}': no API key configured.")
        return None

    import json
    import re
    import urllib.error
    import urllib.request

    prompt = (
        f"Rewrite the Python function `{func_name}` using ONLY Python builtins (no imports, no I/O).\n"
        f"Output ONLY the function definition, no markdown fences.\n\n"
        f"Old source:\n{old_source}\n\n"
        f"Release note:\n{release_note}\n"
    )
    if provider == "groq":
        url = "https://api.groq.com/openai/v1/chat/completions"
        model = os.environ.get("SAFEDEP_GROQ_MODEL") or PROVIDERS["groq"].default_model
    else:
        url = "https://api.deepseek.com/chat/completions"
        model = PROVIDERS["deepseek"].default_model

    body = json.dumps(
        {
            "model": model,
            "temperature": 0,
            "max_tokens": 1024,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers=build_llm_headers(key),
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"].get("content") or ""
        # Strip reasoning <think>...</think> blocks if present
        content = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL).strip()
        if content.startswith("```"):
            lines = content.splitlines()
            content = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:]).strip()
        return content
    except urllib.error.HTTPError as exc:
        try:
            err_body = exc.read().decode("utf-8", errors="replace").strip().replace("\r", " ").replace("\n", " ")[:200]
        except Exception:
            err_body = ""
        detail = f": {err_body}" if err_body else ""
        print(f"[INFO] Live AI failed for '{func_name}': HTTP {exc.code}{detail}")
        return None
    except Exception as exc:
        print(f"[INFO] Live AI failed for '{func_name}': {type(exc).__name__}: {exc}")
        return None


