\# SafeDep project briefing



SafeDep: 5th-sem AIML + SE project. Safe dependency upgrades for Python.

Pre-install repair: AST diff of old vs new library, finds client calls that

break, rewrites them by exact source position. Post-install repair: runs the

client's tests, traces a failing test to the library call, applies a

test-gated patch, reverts if tests do not improve.



\## Layout

\- safedep/    the tool (must NEVER import anything from demo/)

\- tests/      tool tests (never call a real AI provider; keys are removed

&#x20;             by tests/conftest.py)

\- demo/shopkit\_v1, shopkit\_v2, shopkit\_v2\_1, shopkit\_v2\_1\_1  fake library versions

\- demo/storefront   Flask e-commerce client. MUST stay compatible with

&#x20;                   shopkit v1. NEVER run repairs on it; use a copy

\- demo/tools, demo/run\_demo.py, demo/manual\_fixes   demo helpers



\## Environment (Windows, PowerShell)

\- Repo: D:\\AIML\_Project\\SafeDep. venv: D:\\AIML\_Project\\.venv

\- Always `python -m pip ...`, never pip.exe (blocked by Application Control)

\- Never create venvs under the Temp folder

\- .env holds a Groq key: never print it, never commit it



\## Commands that must stay green (with shopkit v1 installed)

\- python -m pytest tests -q

\- python -m pytest demo\\storefront -q

\- install v1:  python -m pip install .\\demo\\shopkit\_v1



\## Rules

\- Work on a git branch, never directly on main. Commit only what I ask.

\- Add a test for every change; never weaken or delete an existing test.

\- Do not touch demo/storefront in place; copy it first.

\- Explain things simply; I am a student and need to present this.



\## Demo (3 acts, on a COPY of demo/storefront)

1 v1 healthy -> 2 blind upgrade to v2 breaks startup -> 3 pre-repair fixes

signatures, manual kit fixes legacy\_discount, post-repair fixes the silent

tax change (calculate\_total). Health check: demo\\tools\\health\_check.py

