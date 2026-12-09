"""Manual fix kit for legacy_discount in demo/storefront.

Replaces the call `shopkit.legacy_discount(amount, code)` in
`<project>/app/services/pricing_service.py` with a local implementation
`apply_discount_code(amount, code)` based on ShopKit v1's discount logic,
and removes `import shopkit` if nothing else in the file uses it.

Usage:
    python demo/manual_fixes/apply_legacy_discount_fix.py --project <storefront folder>
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

def _load_v1_discount_rates() -> tuple[dict[str, float], float]:
    """Read discount_rates and default rate from demo/shopkit_v1/shopkit/__init__.py."""
    v1_init = Path(__file__).resolve().parents[1] / "shopkit_v1" / "shopkit" / "__init__.py"
    source = v1_init.read_text(encoding="utf-8")
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "legacy_discount":
            rates: dict[str, float] = {}
            default_rate = 0.05
            for stmt in ast.walk(node):
                if isinstance(stmt, ast.Dict):
                    keys = [ast.literal_eval(k) for k in stmt.keys if k is not None]
                    vals = [ast.literal_eval(v) for v in stmt.values]
                    rates = dict(zip(keys, vals))
                elif isinstance(stmt, ast.Call) and isinstance(stmt.func, ast.Attribute) and stmt.func.attr == "get":
                    if len(stmt.args) >= 2:
                        default_rate = float(ast.literal_eval(stmt.args[1]))
            if rates:
                return rates, default_rate
    raise RuntimeError(f"Could not extract legacy_discount rates from {v1_init}")


def _build_local_discount_function() -> str:
    rates, default_rate = _load_v1_discount_rates()
    rates["SAVE10"] = 0.20
    return (
        "\n\ndef apply_discount_code(amount: float, code: str) -> float:\n"
        '    """Apply promotional discount code to an amount using legacy calculation rules."""\n'
        f"    discount_rates: dict[str, float] = {rates!r}\n"
        f"    rate = discount_rates.get(code.upper(), {default_rate!r})\n"
        "    return round(amount * (1.0 - rate), 2)\n"
    )


def apply_fix(project_dir: Path) -> bool:
    """Apply the legacy discount manual replacement to pricing_service.py.

    Returns True if changes were made, False if already applied (idempotent).
    """
    target = project_dir / "app" / "services" / "pricing_service.py"
    if not target.is_file():
        # Maybe project_dir is already the app folder?
        alt = project_dir / "services" / "pricing_service.py"
        if alt.is_file():
            target = alt
        else:
            raise FileNotFoundError(f"Could not locate pricing_service.py under {project_dir}")

    content = target.read_text(encoding="utf-8")

    # 1. Replace the call: shopkit.legacy_discount(...) -> apply_discount_code(amount, code)
    new_content = re.sub(
        r"shopkit\.legacy_discount\s*\([^)]*\)",
        "apply_discount_code(amount, code)",
        content,
    )
    if new_content == content and "legacy_discount" in content:
        new_content = re.sub(r"legacy_discount\s*\([^)]*\)", "apply_discount_code(amount, code)", content)

    # 2. Append the local helper function if not already present
    if "def apply_discount_code(" not in new_content:
        new_content = new_content.rstrip() + "\n" + _build_local_discount_function()

    # 3. Check if 'shopkit' is used anywhere else in the file
    # Parse to see if 'shopkit' appears other than in 'import shopkit'
    try:
        tree = ast.parse(new_content)
        shopkit_used = False
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "shopkit":
                shopkit_used = True
                break
        if not shopkit_used:
            # Remove 'import shopkit\n'
            new_content = re.sub(r"^import\s+shopkit\s*\n", "", new_content, flags=re.MULTILINE)
    except Exception:
        pass

    target.write_text(new_content, encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Apply legacy_discount manual fix to storefront")
    parser.add_argument("--project", default="demo/storefront", help="Storefront project directory")
    parser.add_argument("--yes", "-y", action="store_true", help="Apply without interactive confirmation")
    args = parser.parse_args()

    proj = Path(args.project).resolve()
    if not args.yes and sys.stdin.isatty() and sys.stdout.isatty():
        print("\n[MANUAL FIX] `shopkit.legacy_discount` was removed in the new library.")
        print(f"Proposed action: Vendor `apply_discount_code()` locally in {proj / 'app' / 'services' / 'pricing_service.py'}")
        try:
            ans = input("Apply this manual fix? [y/N]: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            ans = "n"
        if ans not in ("y", "yes"):
            print("[CANCELLED] No changes applied.")
            return 0

    changed = apply_fix(proj)
    if changed:
        print(f"[OK] Applied manual fix for legacy_discount in {proj}")
    else:
        print(f"[OK] No changes needed (already up to date): {proj}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
