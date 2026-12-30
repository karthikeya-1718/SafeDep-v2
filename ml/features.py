"""AST-only, deterministic feature extraction for Python function body diffs."""

from __future__ import annotations

import ast
import difflib
from collections import Counter

FEATURE_NAMES: list[str] = [
    "lines_changed",
    "changed_ast_nodes",
    "constants_changed",
    "operators_changed",
    "comparisons_changed",
    "control_flow_changed",
    "calls_added",
    "calls_removed",
    "return_changed",
    "change_reaches_return",
    "size_ratio",
]


def _is_docstring(stmt: ast.stmt) -> bool:
    return (
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Constant)
        and isinstance(stmt.value.value, str)
    )


class _StripDocsAndAnnotations(ast.NodeTransformer):
    """Remove docstrings and type annotations so they never affect features."""

    def _clean_body(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if body and _is_docstring(body[0]):
            body = body[1:]
        cleaned: list[ast.stmt] = []
        for stmt in body:
            res = self.visit(stmt)
            if res is not None:
                if isinstance(res, list):
                    cleaned.extend(res)
                else:
                    cleaned.append(res)
        return cleaned

    def visit_Module(self, node: ast.Module) -> ast.Module:
        node.body = self._clean_body(node.body)
        return node

    def _clean_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef):
        node.returns = None
        for arg in (
            list(node.args.posonlyargs)
            + list(node.args.args)
            + list(node.args.kwonlyargs)
        ):
            arg.annotation = None
        if node.args.vararg is not None:
            node.args.vararg.annotation = None
        if node.args.kwarg is not None:
            node.args.kwarg.annotation = None
        node.body = self._clean_body(node.body)
        return node

    visit_FunctionDef = _clean_func
    visit_AsyncFunctionDef = _clean_func

    def visit_ClassDef(self, node: ast.ClassDef) -> ast.ClassDef:
        node.body = self._clean_body(node.body)
        return node

    def visit_AnnAssign(self, node: ast.AnnAssign):
        if node.value is None:
            return None
        new_node = ast.Assign(targets=[node.target], value=node.value)
        return ast.copy_location(new_node, node)


def _normalize_tree(src: str) -> ast.Module:
    tree = ast.parse(src)
    tree = _StripDocsAndAnnotations().visit(tree)
    ast.fix_missing_locations(tree)
    return tree


def _counter_sym_diff(c1: Counter, c2: Counter) -> int:
    return sum((c1 - c2).values()) + sum((c2 - c1).values())


def _extract_counters(tree: ast.Module) -> dict[str, Counter]:
    ast_nodes: Counter[str] = Counter()
    constants: Counter[tuple[str, str]] = Counter()
    operators: Counter[str] = Counter()
    comparisons: Counter[str] = Counter()
    control_flow: Counter[tuple] = Counter()
    calls: Counter[str] = Counter()
    returns: Counter[str] = Counter()

    for node in ast.walk(tree):
        if not isinstance(node, ast.Module):
            ast_nodes[ast.dump(node)] += 1

        if isinstance(node, ast.Constant):
            val = node.value
            if isinstance(val, (int, float, complex, str)) and not isinstance(val, bool):
                constants[(type(val).__name__, repr(val))] += 1
        elif isinstance(node, (ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.AugAssign)):
            operators[type(node.op).__name__] += 1
        elif isinstance(node, ast.Compare):
            for op in node.ops:
                comparisons[type(op).__name__] += 1
        elif isinstance(node, (ast.If, ast.While)):
            control_flow[(type(node).__name__, ast.dump(node.test))] += 1
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            control_flow[
                (type(node).__name__, ast.dump(node.target), ast.dump(node.iter))
            ] += 1
        elif isinstance(node, ast.Call):
            calls[ast.unparse(node.func)] += 1
        elif isinstance(node, ast.Return):
            returns[ast.dump(node)] += 1

    return {
        "ast_nodes": ast_nodes,
        "constants": constants,
        "operators": operators,
        "comparisons": comparisons,
        "control_flow": control_flow,
        "calls": calls,
        "returns": returns,
    }


def _names_loaded(node: ast.AST) -> set[str]:
    return {
        n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }


def _names_stored(node: ast.AST) -> set[str]:
    out: set[str] = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            out.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(n.name)
    return out


def _stmt_header_key(stmt: ast.stmt) -> str | None:
    if isinstance(stmt, ast.If):
        return f"If:{ast.dump(stmt.test)}"
    if isinstance(stmt, ast.While):
        return f"While:{ast.dump(stmt.test)}"
    if isinstance(stmt, (ast.For, ast.AsyncFor)):
        return f"{type(stmt).__name__}:{ast.dump(stmt.target)}:{ast.dump(stmt.iter)}"
    return None


def _collect_changed_stmts(old_body: list[ast.stmt], new_body: list[ast.stmt]) -> tuple[list[ast.stmt], list[ast.stmt]]:
    """Find changed statements, recursing into matching if/for/while headers."""
    old_dumps = Counter(ast.dump(s) for s in old_body)
    new_dumps = Counter(ast.dump(s) for s in new_body)

    old_rem: list[ast.stmt] = []
    seen_new = new_dumps.copy()
    for s in old_body:
        d = ast.dump(s)
        if seen_new[d] > 0:
            seen_new[d] -= 1
        else:
            old_rem.append(s)

    new_rem: list[ast.stmt] = []
    seen_old = old_dumps.copy()
    for s in new_body:
        d = ast.dump(s)
        if seen_old[d] > 0:
            seen_old[d] -= 1
        else:
            new_rem.append(s)

    # Recurse into uniquely matched control-flow headers to avoid over-tainting
    changed_old: list[ast.stmt] = []
    changed_new: list[ast.stmt] = []
    new_by_hdr: dict[str, list[ast.stmt]] = {}
    for s in new_rem:
        k = _stmt_header_key(s)
        if k is not None:
            new_by_hdr.setdefault(k, []).append(s)

    used_new_ids: set[int] = set()
    for s in old_rem:
        k = _stmt_header_key(s)
        matches = new_by_hdr.get(k, []) if k is not None else []
        if len(matches) == 1 and id(matches[0]) not in used_new_ids:
            ns = matches[0]
            used_new_ids.add(id(ns))
            co1, cn1 = _collect_changed_stmts(s.body, ns.body)
            co2, cn2 = _collect_changed_stmts(s.orelse, ns.orelse)
            changed_old.extend(co1 + co2)
            changed_new.extend(cn1 + cn2)
        else:
            changed_old.append(s)

    for s in new_rem:
        if id(s) not in used_new_ids:
            changed_new.append(s)

    return changed_old, changed_new


def _propagate_taint(
    stmts: list[ast.stmt],
    tainted: set[str],
    control_tainted: bool = False,
) -> bool:
    """Return True if taint reaches any return statement inside stmts."""
    for stmt in stmts:
        if isinstance(stmt, ast.Return):
            if control_tainted or (stmt.value is not None and (_names_loaded(stmt.value) & tainted)):
                return True
        elif isinstance(stmt, ast.If):
            hdr_taint = control_tainted or bool(_names_loaded(stmt.test) & tainted)
            if _propagate_taint(stmt.body, tainted, hdr_taint):
                return True
            if _propagate_taint(stmt.orelse, tainted, hdr_taint):
                return True
        elif isinstance(stmt, ast.While):
            hdr_taint = control_tainted or bool(_names_loaded(stmt.test) & tainted)
            if _propagate_taint(stmt.body, tainted, hdr_taint):
                return True
            if _propagate_taint(stmt.orelse, tainted, hdr_taint):
                return True
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            hdr_taint = control_tainted or bool(_names_loaded(stmt.iter) & tainted)
            if hdr_taint:
                tainted.update(_names_stored(stmt.target))
            if _propagate_taint(stmt.body, tainted, hdr_taint):
                return True
            if _propagate_taint(stmt.orelse, tainted, hdr_taint):
                return True
        elif isinstance(stmt, (ast.Try, ast.With, ast.AsyncWith)):
            for attr in ("body", "orelse", "finalbody"):
                sub = getattr(stmt, attr, None)
                if sub and _propagate_taint(sub, tainted, control_tainted):
                    return True
            if isinstance(stmt, ast.Try):
                for h in stmt.handlers:
                    if _propagate_taint(h.body, tainted, control_tainted):
                        return True
        else:
            if control_tainted or (_names_loaded(stmt) & tainted):
                tainted.update(_names_stored(stmt))
    return False


def _reaches_return(
    body: list[ast.stmt],
    changed_stmts: list[ast.stmt],
    seed_tainted: set[str],
) -> bool:
    tainted = set(seed_tainted)
    for stmt in changed_stmts:
        for node in ast.walk(stmt):
            if isinstance(node, ast.Return):
                return True
        tainted.update(_names_stored(stmt))
    if not tainted:
        return False
    # Fixed-point iteration handles loops and reordered assignments.
    for _ in range(len(body) + 2):
        before = len(tainted)
        if _propagate_taint(body, tainted, False):
            return True
        if len(tainted) == before:
            break
    return False


def _split_module(tree: ast.Module) -> tuple[list[ast.stmt], list[ast.stmt]]:
    """Separate module-level helper/constant stmts from the primary function body."""
    funcs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not funcs:
        return [], tree.body
    target = funcs[-1]
    helpers = [n for n in tree.body if n is not target]
    return helpers, target.body


def _change_reaches_return(old_tree: ast.Module, new_tree: ast.Module) -> int:
    old_helpers, old_body = _split_module(old_tree)
    new_helpers, new_body = _split_module(new_tree)

    old_h_changed, new_h_changed = _collect_changed_stmts(old_helpers, new_helpers)
    seed_old = set().union(*(_names_stored(s) for s in old_h_changed)) if old_h_changed else set()
    seed_new = set().union(*(_names_stored(s) for s in new_h_changed)) if new_h_changed else set()

    changed_old, changed_new = _collect_changed_stmts(old_body, new_body)
    if _reaches_return(old_body, changed_old, seed_old):
        return 1
    if _reaches_return(new_body, changed_new, seed_new):
        return 1
    return 0


def features(old_src: str, new_src: str) -> dict[str, int | float]:
    """Compute AST-only deterministic diff features between old_src and new_src."""
    old_tree = _normalize_tree(old_src)
    new_tree = _normalize_tree(new_src)

    old_lines = ast.unparse(old_tree).splitlines()
    new_lines = ast.unparse(new_tree).splitlines()
    diff_lines = list(difflib.unified_diff(old_lines, new_lines, n=0, lineterm=""))
    lines_changed = sum(
        1 for line in diff_lines if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    )

    c_old = _extract_counters(old_tree)
    c_new = _extract_counters(new_tree)

    old_size = sum(1 for n in ast.walk(old_tree) if not isinstance(n, ast.Module))
    new_size = sum(1 for n in ast.walk(new_tree) if not isinstance(n, ast.Module))
    size_ratio = round(new_size / old_size, 6) if old_size > 0 else 1.0

    return {
        "lines_changed": lines_changed,
        "changed_ast_nodes": _counter_sym_diff(c_old["ast_nodes"], c_new["ast_nodes"]),
        "constants_changed": _counter_sym_diff(c_old["constants"], c_new["constants"]),
        "operators_changed": _counter_sym_diff(c_old["operators"], c_new["operators"]),
        "comparisons_changed": _counter_sym_diff(c_old["comparisons"], c_new["comparisons"]),
        "control_flow_changed": _counter_sym_diff(c_old["control_flow"], c_new["control_flow"]),
        "calls_added": sum((c_new["calls"] - c_old["calls"]).values()),
        "calls_removed": sum((c_old["calls"] - c_new["calls"]).values()),
        "return_changed": int(c_old["returns"] != c_new["returns"]),
        "change_reaches_return": _change_reaches_return(old_tree, new_tree),
        "size_ratio": size_ratio,
    }
