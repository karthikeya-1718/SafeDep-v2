"""Extract real PyPI test-only function pairs from eval/pairs.json."""

from __future__ import annotations

import ast
import csv
import json
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from typing import Any

from ml.features import FEATURE_NAMES, _normalize_tree, features
from ml.label import label_pair
from safedep.restorer import extract_self_contained_function

REPO_ROOT = Path(__file__).resolve().parent.parent
PAIRS_PATH = REPO_ROOT / "eval" / "pairs.json"
ML_DIR = Path(__file__).resolve().parent
ML_CACHE = ML_DIR / "cache"
DEFAULT_INPUTS_PATH = ML_DIR / "real_inputs.json"
DEFAULT_OUT_CSV = ML_DIR / "data" / "real.csv"
DEFAULT_SKIPS_JSON = ML_DIR / "data" / "real_skips.json"

_FORBIDDEN_CALLS = {
    "open",
    "input",
    "eval",
    "exec",
    "compile",
    "__import__",
    "globals",
    "locals",
    "vars",
    "dir",
    "breakpoint",
    "print",
    "getattr",
    "setattr",
    "delattr",
    "object",
}


def parse_spec_from_dir(rel_dir: str) -> tuple[str, str, str]:
    """Parse (dist_name, version, package_subdir) from an eval/pairs.json dir path."""
    parts = Path(rel_dir).parts
    # Expected: eval/cache/<dist>-<ver>/<pkg_subdir>
    folder = parts[-2]
    pkg_sub = parts[-1]
    dist, ver = folder.rsplit("-", 1)
    return dist, ver, pkg_sub


def _has_py_files(directory: Path) -> bool:
    return directory.is_dir() and any(directory.rglob("*.py"))


def _extract_archive(archive: Path, dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    if archive.suffix == ".whl" or archive.suffix == ".zip":
        with zipfile.ZipFile(archive, "r") as zf:
            zf.extractall(dest)
    elif archive.name.endswith(".tar.gz") or archive.suffix == ".tgz":
        with tarfile.open(archive, "r:gz") as tf:
            members = tf.getmembers()
            # Strip top-level sdist folder if present (e.g. pkg-1.0/src/pkg or pkg-1.0/pkg)
            tf.extractall(dest, members=members)
            top_dirs = [p for p in dest.iterdir() if p.is_dir()]
            if len(top_dirs) == 1:
                inner = top_dirs[0]
                src_dir = inner / "src"
                root = src_dir if src_dir.is_dir() else inner
                for child in list(root.iterdir()):
                    target = dest / child.name
                    if not target.exists():
                        child.rename(target)


def _find_cached_archive(wheels_dir: Path, dist: str, ver: str) -> Path | None:
    if not wheels_dir.is_dir():
        return None
    norm_dist = dist.lower().replace("-", "_")
    for f in sorted(wheels_dir.iterdir()):
        low = f.name.lower().replace("-", "_")
        if low.startswith(f"{norm_dist}_{ver}") and (
            f.name.endswith(".whl") or f.name.endswith(".tar.gz") or f.name.endswith(".zip")
        ):
            return f
    return None


def ensure_cached_dir(rel_dir: str, repo_root: Path = REPO_ROOT, ml_cache: Path = ML_CACHE) -> Path:
    """Return local directory for an eval/pairs.json entry, reusing cache or downloading."""
    eval_path = repo_root / rel_dir
    if _has_py_files(eval_path):
        return eval_path

    dist, ver, pkg_sub = parse_spec_from_dir(rel_dir)
    dest_root = ml_cache / f"{dist}-{ver}"
    pkg_dir = dest_root / pkg_sub
    if _has_py_files(pkg_dir):
        return pkg_dir

    wheels_dir = ml_cache / ".wheels"
    wheels_dir.mkdir(parents=True, exist_ok=True)
    archive = _find_cached_archive(wheels_dir, dist, ver)
    if archive is None:
        cmd = [
            sys.executable,
            "-m",
            "pip",
            "download",
            "--no-deps",
            "--quiet",
            "-d",
            str(wheels_dir),
            f"{dist}=={ver}",
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(
                f"Failed to download {dist}=={ver}: {(proc.stderr or proc.stdout).strip()[:300]}"
            )
        archive = _find_cached_archive(wheels_dir, dist, ver)
        if archive is None:
            raise RuntimeError(f"Downloaded archive for {dist}=={ver} not found in {wheels_dir}")

    _extract_archive(archive, dest_root)
    if not _has_py_files(pkg_dir):
        raise RuntimeError(f"Expected package subdir {pkg_dir} not found after extracting {archive}")
    return pkg_dir


def _sig_key(fn: ast.FunctionDef) -> str:
    """Canonical parameter-list key for matching same-signature functions."""
    a = fn.args
    parts = [
        [x.arg for x in a.posonlyargs],
        [x.arg for x in a.args],
        a.vararg.arg if a.vararg else None,
        [x.arg for x in a.kwonlyargs],
        a.kwarg.arg if a.kwarg else None,
        [ast.dump(d) for d in a.defaults],
        [ast.dump(d) if d is not None else None for d in a.kw_defaults],
    ]
    return json.dumps(parts)


def _norm_body_dump(fn: ast.FunctionDef) -> str:
    mod = ast.Module(body=[fn], type_ignores=[])
    clean = _normalize_tree(ast.unparse(mod))
    return ast.dump(ast.Module(body=clean.body[0].body, type_ignores=[]))


def _safety_skip_reason(src: str) -> str | None:
    """Return a skip reason if function touches I/O, globals, decorators, or generators."""
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return f"syntax error: {exc}"
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if not funcs:
        return "no top-level function"
    fn = funcs[-1]
    if fn.decorator_list:
        return "decorated function"
    for node in ast.walk(fn):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return "contains import"
        if isinstance(node, (ast.Global, ast.Nonlocal)):
            return "uses global/nonlocal"
        if isinstance(node, (ast.Yield, ast.YieldFrom)):
            return "generator function"
        if isinstance(node, ast.Await):
            return "async/await"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in _FORBIDDEN_CALLS:
                return f"calls forbidden/unsafe builtin {node.func.id}"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__"):
            return f"uses dunder attribute {node.attr}"
    return None


def _candidate_id(cand: dict[str, Any]) -> str:
    return f"{cand['pair_id']}:{cand['rel_file']}:{cand['func_name']}"


def _const_map(tree: ast.Module, src: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                val = ast.literal_eval(node.value)
                out[node.targets[0].id] = repr(val)
            except Exception:
                pass
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value is not None:
            try:
                val = ast.literal_eval(node.value)
                out[node.target.id] = repr(val)
            except Exception:
                pass
    return out


def discover_in_dirs(
    pair_id: str,
    package: str,
    old_dir: Path,
    new_dir: Path,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Find self-contained same-signature body-changed module-level functions."""
    old_files = {p.relative_to(old_dir).as_posix(): p for p in sorted(old_dir.rglob("*.py"))}
    new_files = {p.relative_to(new_dir).as_posix(): p for p in sorted(new_dir.rglob("*.py"))}
    common = sorted(set(old_files) & set(new_files))

    candidates: list[dict[str, Any]] = []
    skips: list[dict[str, str]] = []

    for rel in common:
        old_file = old_files[rel]
        new_file = new_files[rel]
        try:
            old_text = old_file.read_text(encoding="utf-8")
            new_text = new_file.read_text(encoding="utf-8")
            old_tree = ast.parse(old_text)
            new_tree = ast.parse(new_text)
        except Exception:
            continue

        old_consts = _const_map(old_tree, old_text)
        new_consts = _const_map(new_tree, new_text)
        old_fns = {n.name: n for n in old_tree.body if isinstance(n, ast.FunctionDef)}
        new_fns = {n.name: n for n in new_tree.body if isinstance(n, ast.FunctionDef)}
        for name in sorted(set(old_fns) & set(new_fns)):
            ofn, nfn = old_fns[name], new_fns[name]
            if _sig_key(ofn) != _sig_key(nfn):
                continue
            try:
                old_norm = _norm_body_dump(ofn)
                new_norm = _norm_body_dump(nfn)
            except Exception:
                continue
            refs = {
                n.id
                for n in ast.walk(ofn)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
            } | {
                n.id
                for n in ast.walk(nfn)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
            }
            const_changed = any(
                old_consts.get(r) != new_consts.get(r)
                for r in refs
                if r in old_consts or r in new_consts
            )
            if old_norm == new_norm and not const_changed:
                continue

            old_ext = extract_self_contained_function(old_file, name)
            new_ext = extract_self_contained_function(new_file, name)
            if old_ext is None or new_ext is None:
                if old_ext is None and new_ext is None:
                    why = "not self-contained in either version"
                elif old_ext is None:
                    why = "not self-contained in old version"
                else:
                    why = "not self-contained in new version"
                skips.append(
                    {
                        "pair_id": pair_id,
                        "package": package,
                        "rel_file": rel,
                        "func_name": name,
                        "reason": why,
                    }
                )
                continue

            bad_old = _safety_skip_reason(old_ext)
            bad_new = _safety_skip_reason(new_ext)
            if bad_old or bad_new:
                skips.append(
                    {
                        "pair_id": pair_id,
                        "package": package,
                        "rel_file": rel,
                        "func_name": name,
                        "reason": bad_old or bad_new or "unsafe",
                    }
                )
                continue

            candidates.append(
                {
                    "pair_id": pair_id,
                    "package": package,
                    "rel_file": rel,
                    "func_name": name,
                    "old_src": old_ext,
                    "new_src": new_ext,
                }
            )

    return candidates, skips


def discover_all(
    pairs_path: Path = PAIRS_PATH,
    repo_root: Path = REPO_ROOT,
    ml_cache: Path = ML_CACHE,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Download/reuse all pairs from eval/pairs.json and discover candidate functions."""
    pairs = json.loads(pairs_path.read_text(encoding="utf-8"))
    all_cands: list[dict[str, Any]] = []
    all_skips: list[dict[str, str]] = []
    seen_funcs: set[str] = set()

    for pair in pairs:
        old_dir = ensure_cached_dir(pair["old_dir"], repo_root=repo_root, ml_cache=ml_cache)
        new_dir = ensure_cached_dir(pair["new_dir"], repo_root=repo_root, ml_cache=ml_cache)
        cands, skips = discover_in_dirs(pair["id"], pair["package"], old_dir, new_dir)
        for c in cands:
            cid = _candidate_id(c)
            if cid not in seen_funcs:
                seen_funcs.add(cid)
                all_cands.append(c)
        all_skips.extend(skips)

    return all_cands, all_skips


def build_real_csv_from_candidates(
    candidates: list[dict[str, Any]],
    skips: list[dict[str, str]],
    inputs_path: Path = DEFAULT_INPUTS_PATH,
    out_csv: Path = DEFAULT_OUT_CSV,
    skips_json: Path | None = DEFAULT_SKIPS_JSON,
    timeout: float = 3.0,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Label discovered real candidates using hand-written inputs and write real.csv."""
    input_map: dict[str, Any] = {}
    if inputs_path.is_file():
        input_map = json.loads(inputs_path.read_text(encoding="utf-8"))

    all_skips = list(skips)
    rows: list[dict[str, Any]] = []

    for c in candidates:
        cid = _candidate_id(c)
        entry = input_map.get(cid)
        if not entry:
            all_skips.append(
                {
                    "pair_id": c["pair_id"],
                    "package": c["package"],
                    "rel_file": c["rel_file"],
                    "func_name": c["func_name"],
                    "reason": "no hand-written inputs in real_inputs.json",
                }
            )
            continue
        if isinstance(entry, dict) and entry.get("skip"):
            all_skips.append(
                {
                    "pair_id": c["pair_id"],
                    "package": c["package"],
                    "rel_file": c["rel_file"],
                    "func_name": c["func_name"],
                    "reason": str(entry["skip"]),
                }
            )
            continue
        inputs = entry.get("inputs", []) if isinstance(entry, dict) else entry
        res = label_pair(c["old_src"], c["new_src"], c["func_name"], inputs, timeout=timeout)
        if res is None:
            all_skips.append(
                {
                    "pair_id": c["pair_id"],
                    "package": c["package"],
                    "rel_file": c["rel_file"],
                    "func_name": c["func_name"],
                    "reason": "old version never returned normally on tested inputs",
                }
            )
            continue

        feats = features(c["old_src"], c["new_src"])
        rows.append(
            {
                "candidate_id": cid,
                "pair_id": c["pair_id"],
                "package": c["package"],
                "rel_file": c["rel_file"],
                "func_name": c["func_name"],
                **feats,
                "changed": res["changed"],
                "reason": res["reason"],
            }
        )

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "candidate_id",
        "pair_id",
        "package",
        "rel_file",
        "func_name",
        *FEATURE_NAMES,
        "changed",
        "reason",
    ]
    with out_csv.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    if skips_json is not None:
        skips_json.parent.mkdir(parents=True, exist_ok=True)
        skips_json.write_text(json.dumps(all_skips, indent=2), encoding="utf-8")

    return rows, all_skips


def build_real_dataset(
    inputs_path: Path = DEFAULT_INPUTS_PATH,
    out_csv: Path = DEFAULT_OUT_CSV,
    skips_json: Path | None = DEFAULT_SKIPS_JSON,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Full real dataset pipeline (reuses cache when present)."""
    cands, skips = discover_all()
    return build_real_csv_from_candidates(
        cands, skips, inputs_path=inputs_path, out_csv=out_csv, skips_json=skips_json
    )


if __name__ == "__main__":
    rows, skips = build_real_dataset()
    n1 = sum(int(r["changed"]) for r in rows)
    n0 = len(rows) - n1
    print(f"Wrote {len(rows)} real rows (changed={n1}, unchanged={n0}); skipped={len(skips)}")
