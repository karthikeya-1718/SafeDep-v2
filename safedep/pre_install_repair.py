"""SafeDep Pre-Install Repair Module.

Implements the Pre-Install Repair mode:
1. Combines `api_diff`, `call_graph`, and `risk_ranker` to identify and prioritize affected call sites.
2. Generates patches for syntactical/signature-level breaking changes using deterministic
   `call_fixer` (R2/R3 rules) with strict fallback/AI guard (R5).
3. Produces a clear pre-installation report with summary counts, diffs, and a NEEDS YOU box.
4. Offers execution options:
   - apply_and_install: Apply fixes and install the new library into specified python
   - apply_only: Apply fixes only
   - report_only: Only show report
   - dry_run: Preview diffs without modifying files
5. R4 Safety: Snapshots taken before edits, AST verification after edits with automatic rollback.
"""

from __future__ import annotations

import ast
import difflib
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Union

from .api_diff import get_breaking_changes
from .call_compat import check_call_compatibility
from .call_fixer import (
    FixResult,
    _abs_range,
    _build_breaking_change_map,
    apply_span_edit,
    fix_call,
    patch_file,
)
from .call_graph import get_affected_call_sites
from .environment import install_library
from .patcher import propose_patch
from .risk_ranker import rank_affected_call_sites
from .restorer import (
    archive_old_library,
    detect_library_version,
    extract_self_contained_function,
    find_release_notes_mention,
    generate_function_with_llm,
    get_function_params_and_body,
    record_upgrade_manifest,
    rewrite_attribute_calls_bytes,
    rewrite_from_import_bytes,
    validate_generated_function,
)
from .snapshot import create_snapshot, restore_snapshot


@dataclass
class RepairIssue:
    """Represents an identified issue with repair details."""

    file_path: str
    line_number: int
    function_name: str
    caller_name: str
    breaking_change: str
    issue_type: str  # 'syntactical' or 'behavioral'
    risk_score: float
    risk_level: str
    call_expression: str = ""
    old_signature: Optional[str] = None
    new_signature: Optional[str] = None
    proposed_fix: Optional[str] = None
    patch_diff: Optional[str] = None
    explanation: str = ""
    is_removal: bool = False  # True when the function/method no longer exists at all
    fix_status: str = "applied"  # "applied", "manual", "review", "failed"
    col_offset: int = 0
    end_line: int = 0
    end_col_offset: int = 0


@dataclass
class PreInstallRepairReport:
    """Encapsulates the complete findings and generated patches of Pre-Install Repair."""

    total_issues: int
    syntactical_count: int
    behavioral_count: int
    syntactical_issues: list[RepairIssue] = field(default_factory=list)
    behavioral_issues: list[RepairIssue] = field(default_factory=list)
    patched_files: dict[str, str] = field(default_factory=dict)  # file_path -> new_content
    unified_diffs: dict[str, str] = field(default_factory=dict)  # file_path -> unified diff text
    applied: bool = False
    installed: bool = False
    applied_count: int = 0
    manual_count: int = 0
    review_count: int = 0
    failed_count: int = 0
    snapshot_id: Optional[str] = None
    project_root: Optional[str] = None
    diff_result: Optional[dict[str, Any]] = None

    def to_dict(self) -> dict[str, Any]:
        """Convert report to dictionary format."""
        auto_fixable = [i for i in self.syntactical_issues if i.fix_status == "applied"]
        manual_required = [i for i in self.syntactical_issues if i.fix_status == "manual"]
        review_required = [i for i in self.syntactical_issues if i.fix_status == "review"]
        return {
            "total_issues": self.total_issues,
            "auto_fixable_signature_changes": len(auto_fixable),
            "manual_intervention_required": len(manual_required),
            "review_required": len(review_required),
            "syntactical_issues_fixable_now": self.syntactical_count,
            "behavioral_issues_deferred": self.behavioral_count,
            "syntactical_issues": [
                {
                    "file_path": i.file_path,
                    "line_number": i.line_number,
                    "function_name": i.function_name,
                    "caller_name": i.caller_name,
                    "breaking_change": i.breaking_change,
                    "risk_score": i.risk_score,
                    "risk_level": i.risk_level,
                    "call_expression": i.call_expression,
                    "proposed_fix": i.proposed_fix,
                    "patch_diff": i.patch_diff,
                    "is_removal": i.is_removal,
                    "fix_status": i.fix_status,
                }
                for i in self.syntactical_issues
            ],
            "behavioral_issues": [
                {
                    "file_path": i.file_path,
                    "line_number": i.line_number,
                    "function_name": i.function_name,
                    "caller_name": i.caller_name,
                    "breaking_change": i.breaking_change,
                    "risk_score": i.risk_score,
                    "risk_level": i.risk_level,
                    "explanation": i.explanation,
                }
                for i in self.behavioral_issues
            ],
            "applied": self.applied,
            "installed": self.installed,
            "snapshot_id": self.snapshot_id,
        }


def classify_issue(call_site: dict[str, Any], diff_result: dict[str, Any]) -> tuple[str, Optional[dict[str, Any]]]:
    """Classify a call site issue as either 'syntactical' or 'behavioral'."""
    callee = str(call_site.get("callee_name") or call_site.get("function_name", ""))
    breaking_text = str(call_site.get("breaking_change", ""))

    # 1. Explicitly removed functions
    for fn in diff_result.get("removed_functions", []):
        if fn.get("name") == callee:
            return "syntactical", None

    # 2. Explicitly removed classes
    for cls in diff_result.get("removed_classes", []):
        if cls.get("name") == callee:
            return "syntactical", None

    # 3. Explicitly removed methods
    for m in diff_result.get("removed_methods", []):
        method_name = m.get("method_name", "")
        full_name = f"{m.get('class_name', '')}.{method_name}"
        if callee == method_name or callee == full_name:
            return "syntactical", None

    # 4. Match against changed signatures in api_diff
    for sig in diff_result.get("changed_signatures", []):
        sig_name = sig.get("name", "")
        if sig_name == callee or sig_name.endswith("." + callee) or callee.endswith("." + sig_name):
            return "syntactical", sig

    # 5. Check for signature/parameter keywords in description
    if "[CHANGED SIGNATURE]" in breaking_text or any(
        kw in breaking_text.lower() for kw in ("parameter", "signature", "reordered", "default value", "keyword-only", "removed")
    ):
        return "syntactical", None

    # 6. Behavioral if no structural evidence found in diff
    return "behavioral", None


# ---------------------------------------------------------------------------
# Backwards-compatibility shims
# ---------------------------------------------------------------------------


def generate_patch_with_deepseek(
    call_expression: str,
    breaking_change: str,
    old_signature: Optional[str] = None,
    new_signature: Optional[str] = None,
    code_context: str = "",
    api_key: Optional[str] = None,
    model: str = "deepseek-chat",
) -> str:
    """Thin shim -- delegates to safedep.patcher.propose_patch."""
    return propose_patch(
        code_snippet=call_expression,
        breaking_change_info={
            "breaking_change": breaking_change,
            "old_signature": old_signature,
            "new_signature": new_signature,
            "code_context": code_context,
        },
        api_key=api_key,
        model=model,
    )


def generate_fallback_patch(
    call_expression: str,
    breaking_change: str,
    old_signature: Optional[str] = None,
    new_signature: Optional[str] = None,
) -> str:
    """Thin shim -- delegates to AST fallback inside safedep.patcher."""
    return propose_patch(
        code_snippet=call_expression,
        breaking_change_info={
            "breaking_change": breaking_change,
            "old_signature": old_signature,
            "new_signature": new_signature,
        },
        api_key="",
    )


def _determine_project_root(client_path: Union[str, Path]) -> Path:
    """Determine snapshot project root: parent of client if client has __init__.py, else client."""
    cp = Path(client_path).resolve()
    if cp.is_file():
        cp = cp.parent
    if (cp / "__init__.py").is_file():
        return cp.parent
    return cp


def analyze_pre_install_issues(
    old_path: Union[str, Path],
    new_path: Union[str, Path],
    client_path: Union[str, Path],
    api_key: Optional[str] = None,
    deepseek_model: str = "deepseek-chat",
    library_name: Optional[str] = None,
    project_root: Optional[Union[str, Path]] = None,
) -> PreInstallRepairReport:
    """Analyze a client project against a proposed library upgrade.

    Uses deterministic R2/R3 call_fixer for patch generation.
    """
    if library_name is None:
        try:
            from .environment import resolve_library_source
            lib_src = resolve_library_source(new_path)
            library_name = lib_src.name
        except Exception:
            library_name = None

    resolved_proj_root = Path(project_root).resolve() if project_root else _determine_project_root(client_path)

    # 1. Run api_diff to find breaking changes in the library
    diff_result = get_breaking_changes(old_path, new_path)
    bc_map = _build_breaking_change_map(diff_result)

    # 2. Run call_graph to find affected call sites in the client project
    raw_call_sites = get_affected_call_sites(client_path, diff_result, library_name=library_name)

    # 3. Run risk_ranker to assign risk scores and sort by impact
    ranked_call_sites = rank_affected_call_sites(
        raw_call_sites, project_path=client_path, tier_ordering=True, library_name=library_name
    )

    syntactical_issues: list[RepairIssue] = []
    behavioral_issues: list[RepairIssue] = []

    # Cache file bytes
    file_bytes_cache: dict[str, bytes] = {}

    def get_source_bytes(fp: str) -> bytes:
        if fp not in file_bytes_cache:
            p = Path(fp)
            if p.is_file():
                file_bytes_cache[fp] = p.read_bytes()
            else:
                file_bytes_cache[fp] = b""
        return file_bytes_cache[fp]

    # 4. Generate fixes for each call site
    for site in ranked_call_sites:
        issue_type, sig_meta = classify_issue(site, diff_result)

        fp = site.get("file_path", "")
        line_no = int(site.get("line_number", 0))
        col_no = int(site.get("col_offset", 0))
        end_line_no = int(site.get("end_line") or line_no)
        end_col_no = int(site.get("end_col_offset", 0))

        callee = str(site.get("callee_name") or site.get("function_name", "unknown"))
        caller = str(site.get("caller_name") or site.get("caller", "<module>"))
        expr = str(site.get("call_expression", ""))
        breaking = str(site.get("breaking_change", ""))
        score = float(site.get("risk_score", 1.0))
        level = str(site.get("risk_level", "MEDIUM"))

        old_sig = sig_meta.get("old_signature") if sig_meta else None
        new_sig = sig_meta.get("new_signature") if sig_meta else None

        if sig_meta and sig_meta.get("reasons"):
            reasons_str = "; ".join(sig_meta["reasons"])
            if not breaking or breaking == callee:
                breaking = reasons_str
            elif reasons_str not in breaking:
                breaking = f"{breaking} ({reasons_str})"

        if issue_type == "syntactical":
            is_removal = (
                bool(site.get("is_removal"))
                or any(fn.get("name") == callee for fn in diff_result.get("removed_functions", []))
                or any(cls.get("name") == callee for cls in diff_result.get("removed_classes", []))
                or any(
                    callee in (m.get("method_name", ""), f"{m.get('class_name','')}.{m.get('method_name','')}")
                    for m in diff_result.get("removed_methods", [])
                )
            )

            # Get matching breaking change entry
            bc_entry = bc_map.get(callee, sig_meta or {})
            if is_removal:
                bc_entry = {"is_removal": True, **bc_entry}

            src_bytes = get_source_bytes(fp)
            # Invoke deterministic call_fixer
            fix_res = fix_call(site, bc_entry, src_bytes)

            status = fix_res.status
            proposed_fix: Optional[str] = None
            patch_diff: Optional[str] = None

            if status == "review" and (api_key or os.environ.get("GROQ_API_KEY") or os.environ.get("DEEPSEEK_API_KEY")):
                # R5: Call remote provider ONLY for review sites if key configured
                try:
                    ai_answer = propose_patch(
                        code_snippet=expr,
                        breaking_change_info={
                            "breaking_change": breaking,
                            "old_signature": old_sig,
                            "new_signature": new_sig,
                        },
                        api_key=api_key,
                        model=deepseek_model,
                    )
                    # Validate AI answer: parseable, calls same function, call_compat fits
                    ai_tree = ast.parse(ai_answer)
                    if len(ai_tree.body) == 1 and isinstance(ai_tree.body[0], ast.Expr) and isinstance(ai_tree.body[0].value, ast.Call):
                        ai_call = ai_tree.body[0].value
                        ai_callee = ai_call.func.id if isinstance(ai_call.func, ast.Name) else (ai_call.func.attr if isinstance(ai_call.func, ast.Attribute) else "")
                        if ai_callee == callee:
                            compat = check_call_compatibility(bc_entry.get("old_fn") or old_sig, bc_entry.get("new_fn") or new_sig, ai_call)
                            if compat == "fits":
                                status = "applied"
                                fix_res = FixResult(status="applied", new_call_bytes=ai_answer.encode("utf-8"), reason="AI patch validated")
                except Exception:
                    pass

            if status == "applied" and fix_res.new_call_bytes is not None:
                proposed_fix = fix_res.new_call_bytes.decode("utf-8", errors="replace")
                if expr and proposed_fix and expr != proposed_fix:
                    patch_diff = f"- {expr}\n+ {proposed_fix}"
            elif status == "manual":
                proposed_fix = None
                patch_diff = f"# {expr}  # TODO: `{callee}` was removed or requires manual fix"
            elif status == "review":
                proposed_fix = None
                patch_diff = f"# {expr}  # REVIEW: requires human confirmation"

            syntactical_issues.append(
                RepairIssue(
                    file_path=fp,
                    line_number=line_no,
                    col_offset=col_no,
                    end_line=end_line_no,
                    end_col_offset=end_col_no,
                    function_name=callee,
                    caller_name=caller,
                    breaking_change=breaking,
                    issue_type="syntactical",
                    risk_score=score,
                    risk_level=level,
                    call_expression=expr,
                    old_signature=old_sig,
                    new_signature=new_sig,
                    proposed_fix=proposed_fix,
                    patch_diff=patch_diff,
                    is_removal=is_removal,
                    fix_status=status,
                )
            )
        else:
            explanation = (
                f"Behavioral or structural breaking change ({breaking}). "
                f"Runtime behavior, algorithms, or removed symbols cannot be patched "
                f"pre-installation; verify after installation via test suite."
            )
            behavioral_issues.append(
                RepairIssue(
                    file_path=fp,
                    line_number=line_no,
                    col_offset=col_no,
                    end_line=end_line_no,
                    end_col_offset=end_col_no,
                    function_name=callee,
                    caller_name=caller,
                    breaking_change=breaking,
                    issue_type="behavioral",
                    risk_score=score,
                    risk_level=level,
                    call_expression=expr,
                    explanation=explanation,
                    fix_status="review",
                )
            )

    # 5. Build file-level patched content and unified diffs using bottom-up span edits (in memory)
    patched_files: dict[str, str] = {}
    unified_diffs: dict[str, str] = {}

    by_file: dict[str, list[RepairIssue]] = {}
    for iss in syntactical_issues:
        by_file.setdefault(iss.file_path, []).append(iss)

    for file_path, issues in by_file.items():
        p = Path(file_path)
        if not p.is_file():
            continue
        original_bytes = p.read_bytes()
        src_bytes = original_bytes

        # Sort issues bottom-up by line and col
        sorted_issues = sorted(
            [iss for iss in issues if iss.fix_status == "applied" and iss.proposed_fix],
            key=lambda x: (-x.line_number, -x.col_offset),
        )

        for iss in sorted_issues:
            if iss.proposed_fix:
                start_abs, end_abs = _abs_range(
                    src_bytes, iss.line_number, iss.col_offset, iss.end_line, iss.end_col_offset
                )
                orig_call = src_bytes[start_abs:end_abs]
                new_call = iss.proposed_fix.encode("utf-8")
                if orig_call != new_call:
                    src_bytes = apply_span_edit(
                        src_bytes, iss.line_number, iss.col_offset, iss.end_line, iss.end_col_offset, new_call
                    )

        if src_bytes != original_bytes:
            new_text = src_bytes.decode("utf-8", errors="replace")
            orig_text = original_bytes.decode("utf-8", errors="replace")
            patched_files[file_path] = new_text

            diff = difflib.unified_diff(
                orig_text.splitlines(),
                new_text.splitlines(),
                fromfile=f"a/{Path(file_path).name}",
                tofile=f"b/{Path(file_path).name}",
                lineterm="",
            )
            unified_diffs[file_path] = "\n".join(diff)

    applied_count = sum(1 for i in syntactical_issues if i.fix_status == "applied")
    manual_count = sum(1 for i in syntactical_issues if i.fix_status == "manual")
    review_count = sum(1 for i in syntactical_issues if i.fix_status == "review") + len(behavioral_issues)
    failed_count = sum(1 for i in syntactical_issues if i.fix_status == "failed")
    total_issues = len(syntactical_issues) + len(behavioral_issues)

    return PreInstallRepairReport(
        total_issues=total_issues,
        syntactical_count=len(syntactical_issues),
        behavioral_count=len(behavioral_issues),
        syntactical_issues=syntactical_issues,
        behavioral_issues=behavioral_issues,
        patched_files=patched_files,
        unified_diffs=unified_diffs,
        applied_count=applied_count,
        manual_count=manual_count,
        review_count=review_count,
        failed_count=failed_count,
        project_root=str(resolved_proj_root),
        diff_result=diff_result,
    )


def format_risk_table(report: PreInstallRepairReport) -> str:
    """Format the compact risk table: # | Function | Breaking Change | Risk."""
    all_issues = list(report.syntactical_issues) + list(report.behavioral_issues)
    if not all_issues:
        return ""
    lines = [
        f"  {'#':<3} | {'Function':<20} | {'Breaking Change':<42} | {'Risk':<8}",
        f"  {'-' * 3}-+-{'-' * 20}-+-{'-' * 42}-+-{'-' * 8}",
    ]
    for idx, iss in enumerate(all_issues, 1):
        fn = iss.function_name
        chg = iss.breaking_change
        if len(chg) > 42:
            chg = chg[:39] + "..."
        lines.append(f"  {idx:<3} | {fn:<20} | {chg:<42} | {iss.risk_level:<8}")
    return "\n".join(lines)


def format_pre_install_report(report: PreInstallRepairReport, compact: bool = False) -> str:
    """Produce the clear terminal Pre-Install Repair report."""
    border = "=" * 70
    sub_border = "-" * 70

    auto_fixable = [i for i in report.syntactical_issues if i.fix_status == "applied"]
    manual_required = [i for i in report.syntactical_issues if i.fix_status == "manual"]
    review_required = [i for i in report.syntactical_issues if i.fix_status == "review"]

    lines = []

    # Section 0: Breaking Change Summary and Signature Tables (Requested Demo Format)
    if report.diff_result:
        diff_res = report.diff_result
        rem_fn = len(diff_res.get("removed_functions", []))
        rem_cls = len(diff_res.get("removed_classes", []))
        rem_meth = len(diff_res.get("removed_methods", []))
        chg_sigs = diff_res.get("changed_signatures", [])
        chg_sig_cnt = len(chg_sigs)
        rem_base = len(diff_res.get("removed_base_classes", []))
        rem_const = len(diff_res.get("removed_constants", []))
        rem_mod = len(diff_res.get("removed_modules", []))
        total_bc = rem_fn + rem_cls + rem_meth + chg_sig_cnt + rem_base + rem_const + rem_mod

        lines.extend([
            border,
            f"  Status: {'CRITICAL - BREAKING CHANGES DETECTED' if total_bc > 0 else 'CLEAN - NO BREAKING CHANGES'}",
            f"  Total Breaking Changes: {total_bc}",
            border,
            "SUMMARY BREAKDOWN:",
            f"  * Removed Functions:    {rem_fn}",
            f"  * Removed Classes:      {rem_cls}",
            f"  * Removed Methods:      {rem_meth}",
            f"  * Changed Signatures:   {chg_sig_cnt}",
            f"  * Removed Base Classes: {rem_base}",
            f"  * Removed Constants:    {rem_const}",
            f"  * Removed Modules:      {rem_mod}",
            border,
            "",
        ])

        # Table 1: Function | Breaking Change | Risk
        all_bc_items = []
        for fn in diff_res.get("removed_functions", []):
            all_bc_items.append((fn.get("name", ""), f"Function '{fn.get('name', '')}' was removed", "High", fn.get("signature", ""), "REMOVED"))
        for m in diff_res.get("removed_methods", []):
            all_bc_items.append((f"{m.get('class_name', '')}.{m.get('method_name', '')}", f"Method '{m.get('method_name', '')}' was removed", "High", m.get("signature", ""), "REMOVED"))
        for sig in chg_sigs:
            f_name = sig.get("function_name") or sig.get("name", "")
            changes = sig.get("changes", [])
            desc = "; ".join(c.get("description", "") for c in changes) if changes else "Signature changed"
            all_bc_items.append((f_name, desc, "Medium", sig.get("old_signature", ""), sig.get("new_signature", "")))

        if all_bc_items:
            lines.append("┌────┬─────────────────────────────┬────────────────────────────────────────────────────┬──────────┐")
            lines.append("│ #  │ Function                    │ Breaking Change                                    │ Risk     │")
            lines.append("├────┼─────────────────────────────┼────────────────────────────────────────────────────┼──────────┤")
            for idx, (fn_name, desc, risk, _, _) in enumerate(all_bc_items, 1):
                fn_col = fn_name[:27].ljust(27)
                desc_col = desc[:50].ljust(50)
                risk_col = risk[:8].ljust(8)
                lines.append(f"│ {str(idx).ljust(2)} │ {fn_col} │ {desc_col} │ {risk_col} │")
            lines.append("└────┴─────────────────────────────┴────────────────────────────────────────────────────┴──────────┘")
            lines.append("")

            # Table 2: Function | Old Signature | New Signature
            lines.append("┌─────────────────────────────┬──────────────────────────────────────────────┬────────────────────────────────────────────────┐")
            lines.append("│ Function                    │ Old Signature                                │ New Signature                                  │")
            lines.append("├─────────────────────────────┼──────────────────────────────────────────────┼────────────────────────────────────────────────┤")
            for fn_name, _, _, old_sig, new_sig in all_bc_items:
                fn_col = fn_name[:27].ljust(27)
                old_col = (old_sig or "")[:44].ljust(44)
                new_col = (new_sig or "")[:46].ljust(46)
                lines.append(f"│ {fn_col} │ {old_col} │ {new_col} │")
            lines.append("└─────────────────────────────┴──────────────────────────────────────────────┴────────────────────────────────────────────────┘")
            lines.append("")

    if compact:
        if manual_required:
            lines.append("=" * 70)
            lines.append("  ⚠️  ATTENTION: MANUAL INTERVENTION REQUIRED FOR REMOVED FUNCTIONS!")
            lines.append("=" * 70)
            lines.append(f"  SafeDep detected {len(manual_required)} call site(s) calling functions that were REMOVED in the new version.")
            lines.append("  SafeDep will NOT delete or hallucinate replacements for removed functions.")
            lines.append("  These require manual review / local implementation:")
            for idx, iss in enumerate(manual_required, 1):
                fname = Path(iss.file_path).name
                lines.append(f"    {idx}. `{iss.function_name}` at {fname}:{iss.line_number} -> {iss.call_expression}")
            lines.append("=" * 70)
            lines.append("")
        elif review_required:
            lines.append(f"[!] Dynamic / Review items: {len(review_required)} review needed")
        return "\n".join(lines)

    lines.extend([
        border,
        "  SAFEDEP - PRE-INSTALL REPAIR REPORT",
        border,
        "SUMMARY:",
        f"  * Total issues found:                                 {report.total_issues}",
        f"  * Auto-fixable signature changes:                     {len(auto_fixable)}",
        f"  * Removed functions/methods (manual intervention):    {len(manual_required)}",
        f"  * Behavioral / structural issues (deferred):          {report.behavioral_count}",
        f"  * Summary: {len(auto_fixable)} edits to apply, {len(manual_required)} manual, {len(review_required) + report.behavioral_count} review",
        sub_border,
        "IMPORTANT NOTE ON BEHAVIORAL ISSUES:",
        "  [!] Behavioral and semantic issues (e.g., altered return value ranges,",
        "      internal algorithm modifications, runtime exceptions)",
        "      cannot be safely fixed pre-installation without running the software.",
        "      These issues CAN ONLY BE DETECTED AND VERIFIED AFTER INSTALLATION",
        "      by running the client project's unit and integration test suite.",
        sub_border,
    ])

    # Section 1a: Auto-fixable signature changes
    if auto_fixable:
        lines.append(f"\n[+] AUTO-FIXABLE SIGNATURE CHANGES ({len(auto_fixable)}):")
        lines.append("    (Patches generated via Deterministic Call Fixer / R2 Rules)\n")
        for idx, iss in enumerate(auto_fixable, 1):
            fname = Path(iss.file_path).name
            lines.append(f"  {idx}. [{iss.risk_level}] `{iss.function_name}` in {fname}:{iss.line_number}")
            lines.append(f"     Caller:       `{iss.caller_name}()`")
            lines.append(f"     Issue:        {iss.breaking_change}")
            lines.append(f"     Old Call:     {iss.call_expression}")
            if iss.proposed_fix:
                lines.append(f"     Proposed Fix: {iss.proposed_fix}")
            if iss.patch_diff:
                lines.append(f"     Patch Diff:   {iss.patch_diff.replace(chr(10), ' | ')}")
            lines.append("")

    # Section 1b: Removed functions/methods -- cannot be auto-fixed
    if manual_required:
        lines.append(f"\n[x] REMOVED FUNCTIONS / METHODS -- MANUAL INTERVENTION REQUIRED ({len(manual_required)}):")
        lines.append("    (Cannot auto-fix safely: the function no longer exists in the new version.")
        lines.append("     The original call is shown below. Replace or remove it manually.)\n")
        for idx, iss in enumerate(manual_required, 1):
            fname = Path(iss.file_path).name
            lines.append(f"  {idx}. [{iss.risk_level}] `{iss.function_name}` in {fname}:{iss.line_number}")
            lines.append(f"     Caller:   `{iss.caller_name}()`")
            lines.append(f"     Issue:    `{iss.function_name}` was removed -- no replacement call can be generated.")
            lines.append(f"     Old Call: {iss.call_expression}")
            lines.append(f"     Status:   Cannot auto-fix safely -- manual replacement or removal required.")
            if iss.patch_diff:
                lines.append(f"     Safe Suggestion: Comment out the line -->")
                lines.append(f"       {iss.patch_diff}")
            lines.append("")

    # Section 2: Behavioral / Deferred Issues
    if report.behavioral_issues:
        lines.append(f"\n[!] BEHAVIORAL / STRUCTURAL ISSUES ({report.behavioral_count}):")
        lines.append("    (Must be verified post-installation via test suite)\n")
        for idx, iss in enumerate(report.behavioral_issues, 1):
            fname = Path(iss.file_path).name
            lines.append(f"  {idx}. [{iss.risk_level}] `{iss.function_name}` in {fname}:{iss.line_number}")
            lines.append(f"     Caller:   `{iss.caller_name}()`")
            lines.append(f"     Issue:    {iss.breaking_change}")
            lines.append(f"     Status:   DEFERRED -> Post-install test verification required.")
            lines.append("")

    # Section 3: File Diffs (only for auto-fixable changes)
    auto_fix_diffs = {
        fp: diff for fp, diff in report.unified_diffs.items() if diff.strip()
    }
    if auto_fix_diffs:
        lines.append(sub_border)
        lines.append("GENERATED UNIFIED DIFFS (auto-fixable changes only):")
        for fp, diff in auto_fix_diffs.items():
            lines.append(f"\n--- {fp} ---")
            lines.append(diff.strip())

    # Section 4: NEEDS YOU box (R6)
    needs_you_items = manual_required + review_required
    if needs_you_items:
        lines.append("\n" + "=" * 70)
        lines.append("  NEEDS YOU: SITES REQUIRING HUMAN ACTION OR CONFIRMATION")
        lines.append("=" * 70)
        for idx, iss in enumerate(needs_you_items, 1):
            fname = Path(iss.file_path).name
            loc = f"{fname}:{iss.line_number}"
            lines.append(f"  {idx}. [{iss.fix_status.upper()}] `{iss.function_name}` at {loc}")
            lines.append(f"     Expression: {iss.call_expression}")
            if iss.fix_status == "manual":
                lines.append(f"     Suggested replacement: # {iss.call_expression}  # replace with local implementation or remove")
            else:
                lines.append(f"     Action: Review dynamic call or parameter structure")
            lines.append("")
        lines.append("=" * 70)

    lines.append(border)
    return "\n".join(lines)


def apply_fixes(
    report: PreInstallRepairReport,
    create_backup: bool = True,
    project_root: Optional[Union[str, Path]] = None,
) -> list[str]:
    """Apply generated patches to files on disk with R4 safety guarantees.

    Creates snapshot before editing, validates via ast.parse, and rolls back on failure.
    """
    if not report.patched_files:
        report.applied = True
        return []

    files_to_edit = [Path(fp).resolve() for fp in report.patched_files.keys()]
    proj_root = Path(project_root).resolve() if project_root else (Path(report.project_root).resolve() if report.project_root else _determine_project_root(files_to_edit[0]))

    # R4: Snapshot before applying
    snap = create_snapshot(proj_root, files_to_edit, label="pre-repair")
    report.snapshot_id = snap.snapshot_id
    report.project_root = str(proj_root)

    modified_files: list[str] = []
    syntax_error_occurred = False

    try:
        for file_path, new_content in report.patched_files.items():
            p = Path(file_path)
            is_new = not p.is_file()
            if not is_new and create_backup:
                backup_path = p.with_suffix(p.suffix + ".bak")
                shutil.copy2(p, backup_path)

            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(new_content.encode("utf-8"))
            modified_files.append(str(p))

            # Verify with ast.parse
            try:
                ast.parse(new_content)
            except SyntaxError as syn_err:
                syntax_error_occurred = True
                print(f"\n[ERROR] SyntaxError in patched file {file_path}: {syn_err}", file=sys.stderr)
                break

        if syntax_error_occurred:
            print(f"[RECOVERY] Rolling back all changes using snapshot '{snap.snapshot_id}'...", file=sys.stderr)
            restore_snapshot(proj_root, snap.snapshot_id)
            report.applied = False
            return []

    except Exception as exc:
        print(f"[RECOVERY] Exception during apply, rolling back: {exc}", file=sys.stderr)
        restore_snapshot(proj_root, snap.snapshot_id)
        report.applied = False
        return []

    report.applied = True
    return modified_files


def install_new_library(new_library_spec: str, python: Optional[str] = None) -> bool:
    """Execute library installation into the target python environment."""
    py_exe = python or sys.executable
    target_path = Path(new_library_spec)
    # If passed a package directory (e.g. demo/shopkit_v2_1/shopkit), resolve to the project directory containing pyproject.toml
    if target_path.exists() and not (target_path / "pyproject.toml").is_file():
        try:
            from .environment import resolve_library_source
            lib_src = resolve_library_source(target_path)
            target_path = lib_src.project_dir
        except Exception:
            if (target_path.parent / "pyproject.toml").is_file():
                target_path = target_path.parent

    res = install_library(py_exe, str(target_path))
    return res.success


def _prepare_restored_functions(
    report: PreInstallRepairReport,
    old_path: Union[str, Path],
    client_path: Union[str, Path],
    library_name: Optional[str],
    yes: bool = False,
    new_path: Optional[Union[str, Path]] = None,
    saved_answer: Optional[Union[str, Path]] = None,
) -> None:
    """Offer to restore self-contained removed functions into <client>/_safedep_restored.py."""
    client_p = Path(client_path).resolve()
    client_dir = client_p if client_p.is_dir() else client_p.parent
    lib_name = library_name or Path(old_path).resolve().name
    restored_module = f"{client_dir.name}._safedep_restored" if (client_dir / "__init__.py").is_file() else "_safedep_restored"
    restored_file = client_dir / "_safedep_restored.py"

    seen: list[str] = []
    for iss in report.syntactical_issues:
        if iss.is_removal and iss.fix_status == "manual" and iss.function_name not in seen:
            seen.append(iss.function_name)

    if not seen:
        return

    restored_chunks: list[str] = []
    existing_restored = restored_file.read_bytes().decode("utf-8") if restored_file.is_file() else ""
    py_files = sorted(client_dir.rglob("*.py")) if client_p.is_dir() else [client_p]

    for fn_name in seen:
        code = extract_self_contained_function(old_path, fn_name)
        if code is None:
            print(f"[MANUAL] Removed function '{fn_name}' is not self-contained; keeping manual.")
            continue
        # If the new package's release notes mention this removed function:
        # 1) Try live LLM (temperature=0) -> validate
        # 2) Else try --saved-answer -> validate -> print "saved answer"
        source_label = "old library"
        if new_path is not None:
            note = find_release_notes_mention(new_path, fn_name)
            if note:
                old_info = get_function_params_and_body(old_path, fn_name)
                expected_args = old_info[0] if old_info else []
                llm_code = generate_function_with_llm(code, note, fn_name)
                llm_ok = False
                if llm_code:
                    llm_ok, llm_reason = validate_generated_function(llm_code, fn_name, expected_args)
                    if llm_ok:
                        code = llm_code
                        source_label = "live AI"
                    else:
                        print(f"[INFO] Live AI output failed validation for '{fn_name}': {llm_reason}")
                if not llm_ok and saved_answer is not None and Path(saved_answer).is_file():
                    saved_code = Path(saved_answer).read_text(encoding="utf-8")
                    ok, reason = validate_generated_function(saved_code, fn_name, expected_args)
                    if ok:
                        print(f"[INFO] Using saved answer for '{fn_name}'")
                        code = saved_code
                        source_label = "saved answer"
                    else:
                        print(f"[WARNING] Saved answer for '{fn_name}' failed validation: {reason}")
        print(f"\n[RESTORE CANDIDATE] Removed function '{fn_name}' (source: {source_label}):")
        print(code.rstrip())
        if yes:
            approved = True
        else:
            try:
                ans = input(f"\nRestore '{fn_name}' into {restored_file.name}? [y/N]: ").strip().lower()
                approved = ans in ("y", "yes")
            except (EOFError, KeyboardInterrupt, OSError):
                approved = False
        if not approved:
            print(f"[SKIPPED] Did not restore '{fn_name}'.")
            continue

        if f"def {fn_name}(" not in existing_restored:
            restored_chunks.append(code.rstrip())

        for py_file in py_files:
            if py_file.resolve() == restored_file.resolve() or not py_file.is_file():
                continue
            key = str(py_file)
            if key in report.patched_files:
                cur_bytes = report.patched_files[key].encode("utf-8")
            else:
                cur_bytes = py_file.read_bytes()
            new_bytes, changed_imp = rewrite_from_import_bytes(cur_bytes, lib_name, fn_name, restored_module)
            new_bytes, changed_attr = rewrite_attribute_calls_bytes(new_bytes, lib_name, fn_name, restored_module)
            if changed_imp or changed_attr:
                report.patched_files[key] = new_bytes.decode("utf-8")

    if restored_chunks:
        header = '"""Functions restored by SafeDep from the previous library version."""\n\n'
        base = existing_restored.rstrip() + "\n\n" if existing_restored.strip() else header
        report.patched_files[str(restored_file)] = base + "\n\n".join(restored_chunks) + "\n"


def run_pre_install_repair(
    old_path: Union[str, Path],
    new_path: Union[str, Path],
    client_path: Union[str, Path],
    action: Optional[str] = None,
    api_key: Optional[str] = None,
    install_target: Optional[str] = None,
    interactive: bool = False,
    is_demo_case_1: bool = False,
    library_name: Optional[str] = None,
    project_root: Optional[Union[str, Path]] = None,
    dry_run: bool = False,
    python: Optional[str] = None,
    yes: bool = False,
    skip_removed: bool = False,
    only_removed: bool = False,
    saved_answer: Optional[Union[str, Path]] = None,
    compact: bool = False,
) -> PreInstallRepairReport:
    """Orchestrate the complete Pre-Install Repair workflow."""
    # 1. Run analysis and patch generation
    report = analyze_pre_install_issues(
        old_path=old_path,
        new_path=new_path,
        client_path=client_path,
        api_key=api_key,
        library_name=library_name,
        project_root=project_root,
    )

    # 2. Display the clear report
    if not compact:
        if is_demo_case_1:
            from .utils import format_demo_case_1_report
            diff_res = get_breaking_changes(old_path, new_path)
            print(format_demo_case_1_report(diff_res))
        else:
            print(format_pre_install_report(report, compact=interactive))

    # 3. Determine action
    chosen_action = action
    if dry_run:
        chosen_action = "preview"
    elif chosen_action is None and interactive:
        while True:
            print("\nWhat would you like to do?")
            print("  1. Install New Library (without patches - will break)")
            print("  2. Preview Patches")
            print("  3. Apply Patches + Install New Library")
            print("  4. Exit")
            try:
                choice = input("\nEnter choice [1-4] (default: 4): ").strip()
            except (EOFError, KeyboardInterrupt):
                chosen_action = "report_only"
                break
            if choice == "1":
                chosen_action = "install_only"
                break
            elif choice == "2":
                if report.unified_diffs:
                    print("\n" + "=" * 70)
                    print("PREVIEW GENERATED PATCHES:")
                    print("=" * 70)
                    for fp, diff in report.unified_diffs.items():
                        print(f"--- {fp} ---")
                        print(diff.strip())
                    print("=" * 70)
                else:
                    print("\n[OK] No patch diffs to preview.")
                continue
            elif choice == "3":
                manual_items = [i for i in report.syntactical_issues if i.fix_status == "manual"]
                if manual_items:
                    print("\n" + "!" * 70)
                    print("  [ALERT] REMOVED FUNCTIONS DETECTED!")
                    print(f"  There are {len(manual_items)} call sites to functions that NO LONGER EXIST in the new library.")
                    print("  SafeDep can patch the changed signatures, but removed functions require manual replacement.")
                    try:
                        ans = input("  Proceed with applying patches to changed signatures? [y/N]: ").strip().lower()
                    except (EOFError, KeyboardInterrupt):
                        ans = "n"
                    if ans not in ("y", "yes"):
                        print("  [CANCELLED] No patches applied.")
                        continue
                chosen_action = "apply_and_install"
                break
            else:
                chosen_action = "report_only"
                break

    if not chosen_action:
        chosen_action = "report_only"

    target_spec = install_target or str(new_path)

    if chosen_action == "preview":
        if report.unified_diffs:
            print("\n" + "=" * 70)
            print("PREVIEW GENERATED PATCHES (DRY RUN):")
            print("=" * 70)
            for fp, diff in report.unified_diffs.items():
                print(f"--- {fp} ---")
                print(diff.strip())
            print("=" * 70)
        else:
            print("\n[OK] No patch diffs to preview.")
        return report

    if chosen_action == "install_only":
        target_python = python or sys.executable
        print(f"\n[>>] Installing new library WITHOUT applying patches: {target_spec} using {target_python} ...")
        success = install_new_library(target_spec, python=target_python)
        report.installed = success
        if success:
            print("[OK] Library installed! (Warning: Client code was NOT patched and may crash on startup)")
        else:
            print(f"[!] Warning: Library installation exited with error. Check package spec: {target_spec}")
        return report

    if chosen_action in ("apply_and_install", "1"):
        proj_root_for_lib = Path(project_root).resolve() if project_root else Path(report.project_root or client_path).resolve()
        lib_nm = library_name or Path(old_path).resolve().name
        archive_old_library(proj_root_for_lib, old_path, lib_nm)
        record_upgrade_manifest(proj_root_for_lib, lib_nm, detect_library_version(old_path), detect_library_version(new_path))
        if only_removed:
            report.patched_files = {}
            report.unified_diffs = {}
        if not skip_removed:
            _prepare_restored_functions(report, old_path, client_path, library_name, yes=yes, new_path=new_path, saved_answer=saved_answer)
        if not compact:
            print("\n[>>] Applying fixes to client codebase...")
        create_bak = False if project_root or getattr(report, "snapshot_id", None) else True
        applied = apply_fixes(report, create_backup=create_bak, project_root=project_root)
        if not compact:
            print(f"Applied fixes to {len(applied)} file(s).")
            if report.snapshot_id and report.project_root:
                print(f"Snapshot ID: {report.snapshot_id}")
                print(f"Restore command: python main.py snapshots restore --project {report.project_root} --id {report.snapshot_id}")

        # Post-apply re-scan
        remaining_count = _run_post_apply_rescan(client_path, old_path, new_path, library_name, quiet=compact)
        report._compact_files_changed = len(applied)  # type: ignore[attr-defined]
        report._compact_remaining = remaining_count  # type: ignore[attr-defined]

        target_python = python or sys.executable
        print(f"\n[>>] Installing new library: {target_spec} using {target_python} ...")
        success = install_new_library(target_spec, python=target_python)
        report.installed = success
        if success:
            print("[OK] Library installed successfully!")
        else:
            print(f"[!] Warning: Library installation exited with error. Check package spec: {target_spec}")

    elif chosen_action in ("apply_only", "2"):
        proj_root_for_lib = Path(project_root).resolve() if project_root else Path(report.project_root or client_path).resolve()
        lib_nm = library_name or Path(old_path).resolve().name
        archive_old_library(proj_root_for_lib, old_path, lib_nm)
        record_upgrade_manifest(proj_root_for_lib, lib_nm, detect_library_version(old_path), detect_library_version(new_path))
        if only_removed:
            report.patched_files = {}
            report.unified_diffs = {}
        if not skip_removed:
            _prepare_restored_functions(report, old_path, client_path, library_name, yes=yes, new_path=new_path, saved_answer=saved_answer)
        if not compact:
            print("\n[>>] Applying fixes only (skipping library installation)...")
        # For CLI usage, create_backup=False as snapshots supersede .bak; for programmatic callers create_backup is controlled by argument
        create_bak = False if project_root or getattr(report, "snapshot_id", None) else True
        applied = apply_fixes(report, create_backup=create_bak, project_root=project_root)
        if not compact:
            print(f"Applied fixes to {len(applied)} file(s).")
            if report.snapshot_id and report.project_root:
                print(f"Snapshot ID: {report.snapshot_id}")
                print(f"Restore command: python main.py snapshots restore --project {report.project_root} --id {report.snapshot_id}")

        # Post-apply re-scan
        remaining_count = _run_post_apply_rescan(client_path, old_path, new_path, library_name, quiet=compact)
        report._compact_files_changed = len(applied)  # type: ignore[attr-defined]
        report._compact_remaining = remaining_count  # type: ignore[attr-defined]

    else:
        if not compact:
            print("\n[OK] Report only mode completed. No files were modified.")

    return report


def _run_post_apply_rescan(
    client_path: Union[str, Path],
    old_path: Union[str, Path],
    new_path: Union[str, Path],
    library_name: Optional[str],
    quiet: bool = False,
) -> int:
    """Run Phase 4 analysis on the patched client and print summary of remaining sites."""
    try:
        diff_res = get_breaking_changes(old_path, new_path)
        remaining = get_affected_call_sites(client_path, diff_res, library_name=library_name)
        if not quiet:
            print(f"\n[RE-SCAN AFTER PATCHING]")
            print(f"  * Call sites still breaking: {len(remaining)}")
            for idx, site in enumerate(remaining, 1):
                fn = site.get("callee_name") or site.get("function_name", "unknown")
                fp = Path(site.get("file_path", "")).name
                ln = site.get("line_number", 0)
                compat = site.get("compatibility", "breaks")
                is_rem = site.get("is_removal", False)
                cat = "manual" if is_rem else ("review" if compat == "uncertain" else "auto")
                print(f"    {idx}. {fn} in {fp}:{ln} [{cat}]")
        return len(remaining)
    except Exception as exc:
        if not quiet:
            print(f"[RE-SCAN] Notice: Could not run post-apply re-scan: {exc}")
        return -1
