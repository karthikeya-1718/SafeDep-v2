# SafeDep audit

Date: 2026-12-26. Commit audited: `4f82945` ("final ig").

**Act 3 of the demo does not finish cleanly, and one tool test fails.**

## Results

| Run | Result |
|---|---|
| `pytest tests -q` | **1 failed, 143 passed** (2 integration tests are skipped by default and were not run) |
| `pytest demo\storefront -q` on v1 | 18 passed |
| Act 1: v1 | Healthy, 18 passed |
| Act 2: blind upgrade to v2 | Startup fails: `TypeError: execute_query() got an unexpected keyword argument 'timeout'` (intended) |
| Act 3: pre-repair | 11 of 12 calls fixed; the last one (`legacy_discount`) is left for the manual kit. Tests: 8 failed, 10 passed |
| Act 3: manual kit | All routes load. Tests: 9 failed, 9 passed |
| Act 3: post-repair | Tax fixed (x1.18), but it ends **FAILED: 3 failed, 15 passed** |

How it was run: the tool tests used a clean export of the commit, and the demo used copies of the storefront with a separate venv.
AI keys were off, so the AI repair path is untested.

## Critical: fix before presenting

### 1. The safety check can keep a patch that breaks the code
- **Missed errors:** `safedep/post_install_repair.py:226-231` does not count pytest's `ERROR file` lines as failures. A test file that cannot load therefore looks like zero failures, and the checks at lines 824 and 965 accept it.
- **Broken line:** line 808 adds a `# SafeDep` comment inside the replacement, which cuts off any code after it.
- **Evidence:** in a small test project, `return {"total": price(x), "n": 1}` became the line below. That is a syntax error, but it was kept and reported as "Verification: PASSED".

```python
return {"total": round(price(x) * 1.18, 2)  # SafeDep: factor inferred from failing tests, "n": 1}
```

### 2. The manual kit gives 20% off instead of 10%
- `demo/manual_fixes/apply_legacy_discount_fix.py:46` has `rates["SAVE10"] = 0.20`, which overrides the rate read from v1. It was added in commit `4f82945`.
- **Evidence:** SAVE10 on 100 gives 80.0 instead of 90.0. `tests/test_manual_kit_rates.py` fails, and so does the storefront promo test in Act 3.

### 3. Act 3 cannot pass even with the right discount
- `demo/storefront/tests/test_structure.py` requires the old v1 calls, so any correct repair breaks it.
- **Evidence:** with the kit corrected in a copy, Act 3 ended with 2 failed, 16 passed. The failures were `test_shopkit_call_sites_match_spec` and `test_import_styles`. All 13 tests in `test_storefront.py` passed.
- **Suggestion:** point post-repair at `tests/test_storefront.py`.

### 4. Pre-repair damages Windows line endings
- `safedep/pre_install_repair.py:713` writes text that already has Windows line endings, so `\r\n` becomes `\r\r\n`.
- **Evidence:** all 6 files that pre-repair edited were damaged. Python then counts extra lines; in a small example, a second edit landed at the end of the file instead of on the call.

## High

### 5. The fallback repair tests against the wrong library
- `safedep/post_install_repair.py:956` and `:1002` ignore `--python` and use SafeDep's own environment, which has v1.
- **Evidence:** only the first pytest run used the v2 environment; the next three used SafeDep's own. A correct discount fix, supplied by hand, was rejected.

### 6. Post-repair stops after its first ratio (tax-style) fix
- `safedep/post_install_repair.py:842-854` returns straight away with an empty list of failed issues.
- **Evidence:** in Act 3 it reported 3 unresolved issues without naming them or trying to fix them.

### 7. Demo-specific code is inside the tool
- `safedep/post_install_repair.py:525-538` looks for "promo" in the test name and "SAVE10" in the code.
- `safedep/pre_install_repair.py:886` and `:919` run the demo's manual kit with `--yes` (without asking) if they find it.
- An examiner could call this hard-coding.

### 8. The 3-act demo has no script or full test
- `demo/run_demo.py` shows upgrade and rollback, not repair.
- No test runs post-repair on the storefront.

## Medium

### 9. The health check misses wrong prices
`demo/tools/health_check.py` only checks HTTP status. It said HEALTHY with both the tax and the discount wrong, so show the test results too.

### 10. Tests can get the real Groq key back
`tests/conftest.py` removes the key, but any test that starts `main.py` reloads `.env`. No AI call was seen, but nothing prevents one.

### 11. Example case 2 is broken
`main.py:560-561` uses `target_python` and `debug_flag`, which are not defined there. The `examples/demo_case_2/tests/` folder is also missing.

### 12. shopkit v2.1.1 does not have the tax change it describes
Its header says the total excludes tax, but a 100.0 item still returns 118.0. Use v2.0.0 for the silent tax bug.

## Low

### 13. The docs are out of date
`README.md` says 78 tests, but there are 146. `demo/README.md` names files that do not exist, such as `demo/storefront/app.py`.

### 14. The manual kit edits the real storefront by default
Its `--project` default is `demo/storefront`. Eight leftover `.bak` files and 17 snapshots there suggest repairs have been run on it before.

### 15. The API key could be committed by accident
The outer `D:\AIML_Project` git repo does not ignore `.env`, so `git add .` there would stage it. The SafeDep repo itself does ignore `.env`.

## Suggested order

Fix 1 to 4 first, each with a test, then write the 3-act demo script (8).
