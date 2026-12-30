"""Evaluate SafeDep pre-repair against real PyPI version pairs in eval/pairs.json."""

from __future__ import annotations

import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PAIRS_PATH = Path(__file__).resolve().parent / "pairs.json"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def _pct(num: int, den: int) -> str:
    return f"{(100.0 * num / den):.1f}%" if den else "n/a"


def _extract_json_report(stdout: str) -> dict | None:
    """Extract the JSON object containing 'syntactical_issues' from mixed stdout."""
    dec = json.JSONDecoder()
    pos = 0
    best = None
    while True:
        idx = stdout.find("{", pos)
        if idx == -1:
            break
        try:
            obj, end = dec.raw_decode(stdout, idx)
            if isinstance(obj, dict) and "syntactical_issues" in obj:
                best = obj
            pos = max(end, idx + 1)
        except Exception:
            pos = idx + 1
    return best


def main() -> int:
    pairs = json.loads(PAIRS_PATH.read_text(encoding="utf-8"))
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["SAFEDEP_NO_DOTENV"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("GROQ_API_KEY", None)
    env.pop("DEEPSEEK_API_KEY", None)

    pair_results = []
    tot_broken = 0
    tot_detected = 0
    tot_sig = 0
    tot_sig_fixed = 0
    tot_rem = 0
    tot_rem_flagged = 0
    tot_safe = 0
    tot_over = 0
    llm_fallbacks = 0
    latencies = []

    for pair in pairs:
        old_dir = REPO_ROOT / pair["old_dir"]
        new_dir = REPO_ROOT / pair["new_dir"]
        broken = pair["broken_calls"]
        safe = pair["safe_calls"]

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            client_dir = td_p / "client"
            client_dir.mkdir()
            app_py = client_dir / "app.py"
            app_py.write_text(pair["client_code"], encoding="utf-8")

            cmd = [
                sys.executable,
                str(REPO_ROOT / "main.py"),
                "pre-repair",
                str(old_dir),
                str(new_dir),
                "--client",
                str(client_dir),
                "--action",
                "apply_only",
                "--skip-removed",
                "--yes",
                "--project-root",
                str(td_p),
                "--html-report",
                str(td_p / "diff.html"),
                "--json",
            ]
            t0 = time.perf_counter()
            proc = subprocess.run(
                cmd,
                cwd=str(REPO_ROOT),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            dt = time.perf_counter() - t0
            latencies.append(dt)

            after_text = app_py.read_text(encoding="utf-8")
            stdout = proc.stdout or ""
            lower_out = stdout.lower()
            # Count only real LLM calls, never missing-key info notices
            if "calling llm" in lower_out or (
                "groq llm" in lower_out
                and "no groq_api_key" not in lower_out
                and "detected" in lower_out
            ):
                llm_fallbacks += 1

            data = _extract_json_report(stdout)
            parse_error = data is None

            issues = (data or {}).get("syntactical_issues", [])
            detected_names = {i.get("function_name") for i in issues}
            manual_names = {i.get("function_name") for i in issues if i.get("fix_status") == "manual"}

            det = 0
            sig_n = 0
            sig_ok = 0
            rem_n = 0
            rem_flag = 0
            for b in broken:
                fn = b["func"]
                if fn in detected_names:
                    det += 1
                if b["kind"] == "signature":
                    sig_n += 1
                    if b.get("expected") and b["expected"] in after_text and b["call"] not in after_text:
                        sig_ok += 1
                elif b["kind"] == "removal":
                    rem_n += 1
                    if fn in manual_names:
                        rem_flag += 1

            over = 0
            for s in safe:
                if s not in after_text:
                    over += 1

            tot_broken += len(broken)
            tot_detected += det
            tot_sig += sig_n
            tot_sig_fixed += sig_ok
            tot_rem += rem_n
            tot_rem_flagged += rem_flag
            tot_safe += len(safe)
            tot_over += over

            pair_results.append({
                "id": pair["id"],
                "group": pair.get("group", "original"),
                "returncode": proc.returncode,
                "parse_error": parse_error,
                "latency_s": round(dt, 3),
                "broken": len(broken),
                "detected": det,
                "sig_total": sig_n,
                "sig_fixed": sig_ok,
                "rem_total": rem_n,
                "rem_flagged": rem_flag,
                "safe": len(safe),
                "over_repaired": over,
                "after_code": after_text,
                "stderr": (proc.stderr or "")[:300],
            })

    median_lat = round(statistics.median(latencies), 3) if latencies else 0.0
    summary = {
        "pairs": len(pairs),
        "detection_recall": {"count": tot_detected, "total": tot_broken, "pct": _pct(tot_detected, tot_broken)},
        "repair_success_sig": {"count": tot_sig_fixed, "total": tot_sig, "pct": _pct(tot_sig_fixed, tot_sig)},
        "removals_flagged": {"count": tot_rem_flagged, "total": tot_rem, "pct": _pct(tot_rem_flagged, tot_rem)},
        "over_repair": {"count": tot_over, "total": tot_safe, "pct": _pct(tot_over, tot_safe)},
        "median_latency_s": median_lat,
        "llm_fallbacks": llm_fallbacks,
        "results": pair_results,
    }
    (RESULTS_DIR / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    def _group_row(label: str, items: list[dict]) -> str:
        det = sum(r["detected"] for r in items)
        brk = sum(r["broken"] for r in items)
        sf = sum(r["sig_fixed"] for r in items)
        st = sum(r["sig_total"] for r in items)
        rf = sum(r["rem_flagged"] for r in items)
        rt = sum(r["rem_total"] for r in items)
        ov = sum(r["over_repaired"] for r in items)
        sa = sum(r["safe"] for r in items)
        return f"| {label} | {len(items)} | {det}/{brk} ({_pct(det, brk)}) | {sf}/{st} ({_pct(sf, st)}) | {rf}/{rt} ({_pct(rf, rt)}) | {ov}/{sa} ({_pct(ov, sa)}) |"

    orig_items = [r for r in pair_results if r.get("group") == "original"]
    new_items = [r for r in pair_results if r.get("group") == "new"]

    md = [
        "# PyPI Pre-Repair Evaluation Summary",
        "",
        "| Group | Pairs | Detection recall | Sig Fixed | Rem Flagged | Over-repair |",
        "| --- | --- | --- | --- | --- | --- |",
        _group_row("original", orig_items),
        _group_row("new", new_items),
        _group_row("total", pair_results),
        "",
        f"Median latency per pair: {median_lat}s | LLM fallbacks: {llm_fallbacks}",
        "",
        "| Pair | Group | Exit | Detected | Sig Fixed | Rem Flagged | Over-repair | Latency |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in pair_results:
        status = "PARSE ERROR" if r.get("parse_error") else str(r["returncode"])
        md.append(
            f"| {r['id']} | {r.get('group', 'original')} | {status} | {r['detected']}/{r['broken']} | "
            f"{r['sig_fixed']}/{r['sig_total']} | {r['rem_flagged']}/{r['rem_total']} | "
            f"{r['over_repaired']}/{r['safe']} | {r['latency_s']}s |"
        )
    (RESULTS_DIR / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
