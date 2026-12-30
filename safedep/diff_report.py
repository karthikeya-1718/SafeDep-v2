"""Standalone self-contained HTML diff report generator for SafeDep."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any, Union

from .api_diff import get_breaking_changes


def build_diff_html(
    old_path: Union[str, Path],
    new_path: Union[str, Path],
    old_label: str = "old",
    new_label: str = "new",
) -> str:
    """Build a self-contained HTML diff report comparing old_path and new_path.

    Uses only inline CSS and JS (no external network requests or server).
    """
    diff = get_breaking_changes(old_path, new_path)

    removed_fns = diff.get("removed_functions", [])
    removed_cls = diff.get("removed_classes", [])
    removed_meth = diff.get("removed_methods", [])
    changed_sigs = diff.get("changed_signatures", [])
    added_items = diff.get("added_functions", []) + diff.get("added_classes", [])

    total_removed = len(removed_fns) + len(removed_cls) + len(removed_meth)
    total_changed = len(changed_sigs)
    total_added = len(added_items)

    cards: list[str] = []

    for fn in removed_fns:
        name = html.escape(str(fn.get("name", "")))
        sig = html.escape(str(fn.get("signature", f"def {name}(...)")))
        cards.append(
            f'<div class="card" data-kind="removed">'
            f'<div class="card-head"><span class="fn">{name}</span>'
            f'<span class="badge badge-removed">REMOVED</span></div>'
            f'<div class="cols">'
            f'<div class="box box-old"><div class="lbl">{html.escape(old_label)}</div><code>{sig}</code></div>'
            f'<div class="box box-empty"><div class="lbl">{html.escape(new_label)}</div><em>Removed in {html.escape(new_label)}</em></div>'
            f'</div></div>'
        )

    for m in removed_meth:
        name = html.escape(f"{m.get('class_name', '')}.{m.get('method_name', '')}")
        sig = html.escape(str(m.get("signature", "")))
        cards.append(
            f'<div class="card" data-kind="removed">'
            f'<div class="card-head"><span class="fn">{name}</span>'
            f'<span class="badge badge-removed">REMOVED METHOD</span></div>'
            f'<div class="cols">'
            f'<div class="box box-old"><div class="lbl">{html.escape(old_label)}</div><code>{sig}</code></div>'
            f'<div class="box box-empty"><div class="lbl">{html.escape(new_label)}</div><em>Removed in {html.escape(new_label)}</em></div>'
            f'</div></div>'
        )

    for c in removed_cls:
        name = html.escape(str(c.get("name", "")))
        cards.append(
            f'<div class="card" data-kind="removed">'
            f'<div class="card-head"><span class="fn">{name}</span>'
            f'<span class="badge badge-removed">REMOVED CLASS</span></div>'
            f'<div class="cols">'
            f'<div class="box box-old"><div class="lbl">{html.escape(old_label)}</div><code>class {name}</code></div>'
            f'<div class="box box-empty"><div class="lbl">{html.escape(new_label)}</div><em>Removed in {html.escape(new_label)}</em></div>'
            f'</div></div>'
        )

    for sig in changed_sigs:
        name = html.escape(str(sig.get("function_name") or sig.get("name", "")))
        old_sig = html.escape(str(sig.get("old_signature", "")))
        new_sig = html.escape(str(sig.get("new_signature", "")))
        reasons = "; ".join(str(ch.get("description", "")) for ch in sig.get("changes", []))
        reason_html = f'<div class="reason">{html.escape(reasons)}</div>' if reasons else ""
        cards.append(
            f'<div class="card" data-kind="changed">'
            f'<div class="card-head"><span class="fn">{name}</span>'
            f'<span class="badge badge-changed">CHANGED SIGNATURE</span></div>'
            f'<div class="cols">'
            f'<div class="box box-old"><div class="lbl">{html.escape(old_label)}</div><code>{old_sig}</code></div>'
            f'<div class="box box-new"><div class="lbl">{html.escape(new_label)}</div><code>{new_sig}</code></div>'
            f'</div>{reason_html}</div>'
        )

    for item in added_items:
        name = html.escape(str(item.get("name", "")))
        sig = html.escape(str(item.get("signature", name)))
        cards.append(
            f'<div class="card" data-kind="added">'
            f'<div class="card-head"><span class="fn">{name}</span>'
            f'<span class="badge badge-added">ADDED</span></div>'
            f'<div class="cols">'
            f'<div class="box box-empty"><div class="lbl">{html.escape(old_label)}</div><em>Not present</em></div>'
            f'<div class="box box-new"><div class="lbl">{html.escape(new_label)}</div><code>{sig}</code></div>'
            f'</div></div>'
        )

    cards_html = "\n".join(cards) if cards else '<p class="empty">No API differences detected.</p>'

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>SafeDep Diff: {html.escape(old_label)} to {html.escape(new_label)}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; background: #f8fafc; color: #0f172a; margin: 0; padding: 2rem; }}
  .wrap {{ max-width: 1000px; margin: 0 auto; }}
  h1 {{ margin: 0 0 0.25rem 0; font-size: 1.75rem; }}
  .sub {{ color: #475569; margin-bottom: 1.5rem; }}
  .summary {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 1rem; margin-bottom: 1.5rem; }}
  .kpi {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; padding: 1rem; }}
  .kpi-lbl {{ font-size: 0.85rem; color: #64748b; }}
  .kpi-val {{ font-size: 1.75rem; font-weight: 700; margin-top: 0.25rem; }}
  .filters {{ display: flex; gap: 0.5rem; margin-bottom: 1.5rem; flex-wrap: wrap; }}
  .btn {{ border: 1px solid #cbd5e1; background: #fff; padding: 0.45rem 0.9rem; border-radius: 8px; cursor: pointer; font-weight: 600; }}
  .btn.active {{ background: #4f46e5; color: #fff; border-color: #4f46e5; }}
  .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 10px; margin-bottom: 1rem; overflow: hidden; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; padding: 0.75rem 1rem; background: #f1f5f9; border-bottom: 1px solid #e2e8f0; }}
  .fn {{ font-family: monospace; font-weight: 700; font-size: 1rem; }}
  .badge {{ font-size: 0.72rem; font-weight: 700; padding: 0.2rem 0.6rem; border-radius: 999px; }}
  .badge-removed {{ background: #f3e8ff; color: #6b21a8; }}
  .badge-changed {{ background: #fef3c7; color: #92400e; }}
  .badge-added {{ background: #dcfce7; color: #166534; }}
  .cols {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; padding: 1rem; }}
  .box {{ padding: 0.75rem; border-radius: 8px; border: 1px solid #e2e8f0; }}
  .box-old {{ background: #fef2f2; border-color: #fecaca; }}
  .box-new {{ background: #ecfdf5; border-color: #a7f3d0; }}
  .box-empty {{ background: #f8fafc; color: #64748b; }}
  .lbl {{ font-size: 0.72rem; font-weight: 700; text-transform: uppercase; margin-bottom: 0.35rem; }}
  code {{ font-family: monospace; font-size: 0.88rem; word-break: break-all; }}
  .reason {{ padding: 0.6rem 1rem; background: #eff6ff; border-top: 1px solid #dbeafe; font-size: 0.88rem; color: #1e40af; }}
  .hidden {{ display: none; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>SafeDep API Diff Report</h1>
  <div class="sub">Comparing <code>{html.escape(old_label)}</code> &rarr; <code>{html.escape(new_label)}</code></div>
  <div class="summary">
    <div class="kpi"><div class="kpi-lbl">Removed</div><div class="kpi-val">{total_removed}</div></div>
    <div class="kpi"><div class="kpi-lbl">Changed Signatures</div><div class="kpi-val">{total_changed}</div></div>
    <div class="kpi"><div class="kpi-lbl">Added</div><div class="kpi-val">{total_added}</div></div>
  </div>
  <div class="filters">
    <button class="btn active" onclick="filterCards('all', this)">All ({total_removed + total_changed + total_added})</button>
    <button class="btn" onclick="filterCards('removed', this)">Removed ({total_removed})</button>
    <button class="btn" onclick="filterCards('changed', this)">Changed Signatures ({total_changed})</button>
    <button class="btn" onclick="filterCards('added', this)">Added ({total_added})</button>
  </div>
  <div id="cards">
    {cards_html}
  </div>
</div>
<script>
function filterCards(kind, btn) {{
  document.querySelectorAll('.btn').forEach(b => b.classList.remove('active'));
  btn.classList.add('active');
  document.querySelectorAll('.card').forEach(c => {{
    if (kind === 'all' || c.getAttribute('data-kind') === kind) {{
      c.classList.remove('hidden');
    }} else {{
      c.classList.add('hidden');
    }}
  }});
}}
</script>
</body>
</html>
"""


def default_diff_report_path(old_path: Union[str, Path], new_path: Union[str, Path]) -> Path:
    """Return default safedep_diff_<old>_to_<new>.html path in the current folder."""
    old_p = Path(old_path).resolve()
    new_p = Path(new_path).resolve()
    old_name = old_p.parent.name if old_p.name == "shopkit" else old_p.name
    new_name = new_p.parent.name if new_p.name == "shopkit" else new_p.name
    return Path.cwd() / f"safedep_diff_{old_name}_to_{new_name}.html"


def write_diff_html(
    old_path: Union[str, Path],
    new_path: Union[str, Path],
    output_path: Union[str, Path, None] = None,
    old_label: str | None = None,
    new_label: str | None = None,
) -> Path:
    """Generate and write the standalone HTML diff report, returning its resolved Path."""
    out = Path(output_path) if output_path else default_diff_report_path(old_path, new_path)
    old_lbl = old_label or (Path(old_path).resolve().parent.name if Path(old_path).name == "shopkit" else Path(old_path).name)
    new_lbl = new_label or (Path(new_path).resolve().parent.name if Path(new_path).name == "shopkit" else Path(new_path).name)
    content = build_diff_html(old_path, new_path, old_label=old_lbl, new_label=new_lbl)
    out.write_text(content, encoding="utf-8")
    return out.resolve()


def format_compact_table(
    diff: dict[str, Any],
    width: int = 100,
) -> str:
    """Format API diff data as a single compact ASCII table wrapped to width columns.

    Columns: Function | Old Signature | New Signature
    Long signatures wrap inside their cell and are never truncated.
    Removed items show REMOVED in the New Signature column.
    """
    import textwrap

    rows: list[tuple[str, str, str]] = []
    for fn in diff.get("removed_functions", []):
        name = str(fn.get("name", ""))
        sig = str(fn.get("signature", f"def {name}(...)"))
        rows.append((name, sig, "REMOVED"))
    for m in diff.get("removed_methods", []):
        name = f"{m.get('class_name', '')}.{m.get('method_name', '')}"
        sig = str(m.get("signature", ""))
        rows.append((name, sig, "REMOVED"))
    for c in diff.get("removed_classes", []):
        name = str(c.get("name", ""))
        rows.append((name, f"class {name}", "REMOVED"))
    for sig in diff.get("changed_signatures", []):
        name = str(sig.get("function_name") or sig.get("name", ""))
        old_sig = str(sig.get("old_signature", ""))
        new_sig = str(sig.get("new_signature", ""))
        rows.append((name, old_sig, new_sig))

    # Reserve borders: "| " + col1 + " | " + col2 + " | " + col3 + " |" -> 10 chars overhead
    usable = max(30, width - 10)
    w_fn = max(8, max((len(r[0]) for r in rows), default=8))
    w_fn = min(w_fn, max(12, usable - 30))
    rem = max(20, usable - w_fn)
    w_old = rem // 2
    w_new = rem - w_old

    def _wrap_cell(text: str, col_w: int) -> list[str]:
        if not text:
            return [""]
        return textwrap.wrap(text, width=col_w, break_long_words=True, break_on_hyphens=False) or [""]

    sep = f"+-{'-' * w_fn}-+-{'-' * w_old}-+-{'-' * w_new}-+"
    lines: list[str] = [
        sep,
        f"| {'Function'.ljust(w_fn)} | {'Old Signature'.ljust(w_old)} | {'New Signature'.ljust(w_new)} |",
        sep,
    ]
    if not rows:
        empty = "No removed or changed items."
        lines.append(f"| {empty.ljust(len(sep) - 4)} |")
        lines.append(sep)
        return "\n".join(lines)

    for fn_name, old_sig, new_sig in rows:
        c1 = _wrap_cell(fn_name, w_fn)
        c2 = _wrap_cell(old_sig, w_old)
        c3 = _wrap_cell(new_sig, w_new)
        height = max(len(c1), len(c2), len(c3))
        for i in range(height):
            s1 = (c1[i] if i < len(c1) else "").ljust(w_fn)
            s2 = (c2[i] if i < len(c2) else "").ljust(w_old)
            s3 = (c3[i] if i < len(c3) else "").ljust(w_new)
            lines.append(f"| {s1} | {s2} | {s3} |")
        lines.append(sep)
    return "\n".join(lines)
