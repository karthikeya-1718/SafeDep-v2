SAFEDEP - SOURCE OF TRUTH FOR CLAUDE CODE (wins over README and old tests)



=== WHAT IT IS ===

5th-sem AIML + SE project, team of 3, repo SafeDep-v2, Python only.

Upgrade a library without breaking the client: pre-install repair (AST diff,

fix breaking calls, ask before restoring removed functions) and post-install

repair (tests find silent behavior changes, test-gated fix).

Client: demo/storefront (keep small, do NOT add complexity). Library: shopkit.



=== HOW TO WORK ===

One phase at a time, own git branch, tests first. Stop after each phase and

show test output + git diff --stat. Ask before trade-offs. Read only needed

files. Demo runs on a fresh COPY of the storefront. No test calls a real AI.

Never hardcode expected values. Repair never edits tests. Explain in simple

words. Update PROGRESS.md and PRESENTATION\_NOTES.md after each phase.

Installs are NORMAL pip installs (python -m pip), never editable.



=== LIBRARY VERSIONS (folders demo/shopkit\_v1, shopkit\_v2\_1, shopkit\_v2\_1\_1) ===

v1.0.0   baseline. Tax 18%. SAVE10=10%, SAVE20=20%, HALF=50%.

v2.1.0   vs 1.0.0, ONLY: fetch\_user\_profile requires auth\_token;

&#x20;        execute\_query loses timeout.

v2.1.1   vs 2.1.0, ONLY: set\_notification\_channel default removed;

&#x20;        legacy\_discount params reordered to (code, amount);

&#x20;        legacy\_discount SAVE10 rate 0.10 -> 0.20 (the silent change);

&#x20;        format\_invoice REMOVED;

&#x20;        calculate\_total body rewritten, SAME results (harmless).

Tax 18% everywhere. Delete shopkit\_v2 (2.0.0) once nothing uses it.



=== STOREFRONT TESTS (behavior only, never source shape) ===

Backpack 100: total 118.00; SAVE10 106.20; SAVE20 94.40; HALF 59.00;

orders show the invoice line. Retire test\_structure.py checks that fail after

a correct repair. Expected: after Act 1 all pass; after Act 2 all pass EXCEPT

SAVE10; after Act 3 all pass.



=== DEMO FLOW ===

Start: v1.0.0 installed, store works, no errors, total 118.00, SAVE10 106.20.

Act 1: stop server, install 2.1.0, start: TypeError (timeout). Run SafeDep

&#x20; (1.0.0 -> 2.1.0). Expect 9 calls auto-fixed (6 auth\_token, 3 timeout), 2

&#x20; harmless execute\_query calls untouched. Store runs, same prices.

Act 2: install 2.1.1, start: fails (format\_invoice import). Run SafeDep

&#x20; (2.1.0 -> 2.1.1). Expect 2 auto-fixes (channel argument; legacy\_discount

&#x20; arguments passed by keyword), 1 harmless set\_notification\_channel call

&#x20; untouched, 1 removed function. For format\_invoice show the proposed code and

&#x20; ask y/N. On y: copy it from the OLD library source into the client (module

&#x20; <client>/\_safedep\_restored.py), change only the import line. On n: change

&#x20; nothing. Store runs, orders show the invoice line.

Act 3 (continues): add backpack, apply SAVE10 -> 94.40 (wrong, should be

&#x20; 106.20). Run SafeDep post-repair: trace failing test -> client call ->

&#x20; legacy\_discount; its body differs between 2.1.0 and 2.1.1; propose restoring

&#x20; the 2.1.0 function in \_safedep\_restored.py and pointing the call at it; ask

&#x20; y/N; apply; run tests; revert if tests do not improve. Restart: SAVE10

&#x20; 106.20, all tests pass.

&#x20; The ratio rule (x1.125) may run only as a last-resort fallback AFTER restore;

&#x20; it would break SAVE20/HALF, so the test gate must reject it.



=== SAFEDEP BEHAVIOR REQUIRED ===

\- Before any upgrade, copy the installed package into

&#x20; .safedep/libs/<name>/<version>/ so old source is always available.

\- Restore only if the function is self-contained (builtins, parameters,

&#x20; copied module constants); otherwise it stays manual.

\- Prompts need y/N, with --yes for tests and the runner.

\- Gate counts pytest collection ERRORs and any non-zero exit as failure.

\- Edits are byte-exact (preserve CRLF); snapshot before every edit.



=== PHASES ===

P0 Audit fixes (AUDIT.md numbers): 1, 3-11, 15. Items 2, 12, 14 obsolete

&#x20;  (delete demo/manual\_fixes, rewrite libs). Remove demo-specific code from

&#x20;  safedep/ (the promo/SAVE10 heuristic, auto-run of the kit). Tests never

&#x20;  reload .env. Health check also runs behavior tests. Remove stale .bak and

&#x20;  snapshot files, ignore .env in the outer repo, commit CLAUDE.md.

P1 Libraries 2.1.0 and 2.1.1 + behavior tests.

P2 Reset command: restore the original storefront, uninstall, install v1.0.0.

P3 Act 1 end to end.

P4 Act 2: restore removed function with y/N.

P5 Act 3: restore changed function, test-gated.

P6 One demo runner for all acts, PASS/FAIL checklist; done when it passes

&#x20;  twice in a row from a clean checkout.



=== LATER (after P6, in order) ===

L1 `diff` command: standalone HTML opens in the browser automatically

&#x20;  (--no-open for tests). Side-by-side, highlighted, installed version vs the

&#x20;  version being installed, including changed function bodies. Runs BEFORE

&#x20;  install. Source: local folder or name==version (download, never install).

L2 Version badge, top right of every store page, read from the installed

&#x20;  shopkit at runtime.

L3 Watch list before install: same-signature functions whose body changed,

&#x20;  with a warning when no test covers them.

L4 ML predictor (confirm with teacher). Task: P(output changes) for a changed

&#x20;  body. Data: (a) synthetic: >=500 small pure-Python functions, behavior-

&#x20;  changing and behavior-preserving mutations, labels from RUNNING both

&#x20;  versions on generated inputs; (b) real: >=20 PyPI version pairs, TEST ONLY.

&#x20;  Features: counts of changed AST nodes, constants/operators/comparisons

&#x20;  changed, control flow changed, changed nodes reach a return, size ratio.

&#x20;  Model: tree ensemble (scikit-learn, optional dependency; rule fallback

&#x20;  without it). Evaluation: split by library; precision/recall/PR-AUC vs

&#x20;  baselines (flag all; constant/operator changed; reaches return); error

&#x20;  analysis; report honestly even if it does not win; never tune on the demo.

&#x20;  Use: the score ranks the watch list and prints before Act 2 install.

L5 Evaluation on real version pairs: cached, reproducible, build/file/error-

&#x20;  level metrics, results table.

L6 Stable --json for every command; README, architecture diagram, limitations,

&#x20;  demo script, report, abstract.

Stretch (cut first): rename suggestions, LLM-assisted restore when old source

is missing (validated), GitHub Action, VS Code extension.



=== LIMITS (state honestly) ===

Python only; direct calls only; pure-Python libraries; post-repair needs tests

that cover the change; AI never decides alone.



Other known bugs: there was an unexpected error coming up, (Type error) it was coming even when I opened the store with v1.0.0 and click something. when I asked what the error was, antigravity told, the other version weren't deleted still soo that error was coming up

