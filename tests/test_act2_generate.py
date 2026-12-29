"""Tests for Act 2 v2: release notes, validation, --skip-removed, --only-removed, --saved-answer."""

from __future__ import annotations

import ast
from pathlib import Path

from safedep.pre_install_repair import run_pre_install_repair
from safedep.restorer import find_release_notes_mention, validate_generated_function


def _make_lib(root: Path, name: str, version: str, code: str, release_notes: str = "") -> Path:
    pkg = root / name
    pkg.mkdir(parents=True, exist_ok=True)
    (pkg / "__init__.py").write_text(f'__version__ = "{version}"\n' + code, encoding="utf-8")
    if release_notes:
        (pkg / "RELEASE_NOTES.md").write_text(release_notes, encoding="utf-8")
    return pkg


def test_find_release_notes_mention(tmp_path: Path):
    pkg = _make_lib(tmp_path, "mylib", "2.0.0", "", release_notes="legacy_discount removed; SAVE10 is now 20%.\n")
    note = find_release_notes_mention(pkg, "legacy_discount")
    assert note is not None
    assert "20%" in note
    assert find_release_notes_mention(pkg, "other_fn") is None


def test_validate_generated_function_accepts_safe_and_rejects_unsafe():
    good = (
        "def calc(amount: float, code: str) -> float:\n"
        "    rates = {'SAVE10': 0.20}\n"
        "    return round(amount * (1.0 - rates.get(code.upper(), 0.05)), 2)\n"
    )
    ok, msg = validate_generated_function(good, "calc", ["amount", "code"], sample_calls=[(100.0, "SAVE10")])
    assert ok is True, msg

    bad_import = "import os\ndef calc(amount, code):\n    return float(amount)\n"
    assert validate_generated_function(bad_import, "calc", ["amount", "code"])[0] is False

    bad_eval = "def calc(amount, code):\n    return float(eval('amount'))\n"
    assert validate_generated_function(bad_eval, "calc", ["amount", "code"])[0] is False

    bad_dunder = "def calc(amount, code):\n    return float(amount.__class__.__mro__.__len__())\n"
    assert validate_generated_function(bad_dunder, "calc", ["amount", "code"])[0] is False

    bad_sig = "def calc(code, amount):\n    return float(amount)\n"
    assert validate_generated_function(bad_sig, "calc", ["amount", "code"])[0] is False


def test_skip_removed_and_only_removed_with_saved_answer(tmp_path: Path):
    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "def sig_fn(a: int, b: int) -> int:\n    return a + b\n\n"
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.9, 2)\n",
    )
    new_lib = _make_lib(
        tmp_path / "new",
        "mylib",
        "2.0.0",
        "def sig_fn(b: int, a: int) -> int:\n    return a + b\n",
        release_notes="drop_fn removed; SAVE10 is now 20%.\n",
    )
    saved = tmp_path / "saved_drop_fn.py"
    saved.write_text(
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.8, 2)\n",
        encoding="utf-8",
    )

    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    svc.write_text(
        "import mylib\n"
        "from mylib import sig_fn\n\n"
        "def run(a, b, amount, code):\n"
        "    return sig_fn(a, b) + mylib.drop_fn(amount, code)\n",
        encoding="utf-8",
    )

    # 1) --skip-removed: signature fixed, drop_fn NOT restored
    run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=True,
        skip_removed=True,
    )
    assert not (client / "_safedep_restored.py").exists()
    assert "sig_fn(b, a)" in svc.read_text(encoding="utf-8")

    # 2) --only-removed with --saved-answer: restores drop_fn from saved answer
    run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=True,
        only_removed=True,
        saved_answer=saved,
    )
    restored = client / "_safedep_restored.py"
    assert restored.is_file()
    restored_src = restored.read_text(encoding="utf-8")
    assert "0.8" in restored_src
    ast.parse(restored_src)


def test_generate_function_with_llm_fake_client(monkeypatch):
    import json
    from unittest.mock import MagicMock, patch
    from safedep.restorer import generate_function_with_llm

    monkeypatch.setenv("GROQ_API_KEY", "fake-key")
    payload = {"choices": [{"message": {"content": "def calc(amount: float, code: str) -> float:\n    return round(amount * 0.8, 2)"}}]}
    mock_resp = MagicMock()
    mock_resp.read.return_value = json.dumps(payload).encode("utf-8")
    mock_resp.__enter__.return_value = mock_resp

    with patch("urllib.request.urlopen", return_value=mock_resp) as mock_open:
        out = generate_function_with_llm("def calc(amount, code):\n    return round(amount * 0.9, 2)", "SAVE10 is now 20%", "calc")

    assert out is not None and "0.8" in out
    req = mock_open.call_args[0][0]
    sent = json.loads(req.data.decode("utf-8"))
    assert sent["temperature"] == 0


def test_llm_invalid_falls_back_to_saved_answer(tmp_path: Path, monkeypatch, capsys):
    from unittest.mock import patch

    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.9, 2)\n",
    )
    new_lib = _make_lib(
        tmp_path / "new",
        "mylib",
        "2.0.0",
        "",
        release_notes="drop_fn removed; rate is now 20%.\n",
    )
    saved = tmp_path / "saved.py"
    saved.write_text("def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.8, 2)\n", encoding="utf-8")
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    (client / "svc.py").write_text("from mylib import drop_fn\n\ndef run(a, c):\n    return drop_fn(a, c)\n", encoding="utf-8")

    with patch("safedep.pre_install_repair.generate_function_with_llm", return_value="import os\ndef drop_fn(amount, code):\n    return 0.0\n"):
        run_pre_install_repair(
            old_path=old_lib,
            new_path=new_lib,
            client_path=client,
            action="apply_only",
            library_name="mylib",
            project_root=proj,
            yes=True,
            only_removed=True,
            saved_answer=saved,
        )
    out = capsys.readouterr().out
    assert "saved answer" in out.lower()
    assert "0.8" in (client / "_safedep_restored.py").read_text(encoding="utf-8")


def test_post_repair_restores_changed_function_in_restored_module(tmp_path: Path, monkeypatch):
    import io
    import os
    from safedep.post_install_repair import run_post_install_repair

    def _build(case_dir: Path, old_rate: float, test_expect: float):
        proj = case_dir / "proj"
        arch = proj / ".safedep" / "libs" / "mylib" / "1.0.0"
        arch.mkdir(parents=True)
        (arch / "__init__.py").write_text(
            f'__version__ = "1.0.0"\n'
            f"def disc(amount: float, code: str) -> float:\n"
            f"    rates = {{'A': {old_rate}, 'B': 0.20}}\n"
            f"    return round(amount * (1.0 - rates.get(code, 0.05)), 2)\n",
            encoding="utf-8",
        )
        from safedep.restorer import record_upgrade_manifest
        record_upgrade_manifest(proj, "mylib", "1.0.0", "2.0.0")
        client = proj / "app"
        client.mkdir(parents=True)
        (client / "__init__.py").write_text("", encoding="utf-8")
        restored = client / "_safedep_restored.py"
        restored.write_bytes(
            (
                "def disc(amount: float, code: str) -> float:\n"
                "    rates = {'A': 0.20, 'B': 0.20}\n"
                "    return round(amount * (1.0 - rates.get(code, 0.05)), 2)\n"
            ).encode("utf-8")
        )
        (client / "svc.py").write_text(
            "from app._safedep_restored import disc\n\ndef apply_d(a, c):\n    return disc(a, c)\n",
            encoding="utf-8",
        )
        tf = proj / "test_d.py"
        tf.write_text(
            "from app.svc import apply_d\n\n"
            f"def test_a():\n    assert apply_d(100.0, 'A') == {test_expect}\n\n"
            "def test_b():\n    assert apply_d(100.0, 'B') == 80.0\n",
            encoding="utf-8",
        )
        return proj, client, restored, tf

    # y restores and preserves rate B
    proj, client, restored, tf = _build(tmp_path / "yes", 0.10, 90.0)
    monkeypatch.setenv("PYTHONPATH", str(proj))
    rep = run_post_install_repair(test_target=tf, client_path=client, cwd=proj, yes=True)
    assert rep.final_tests_passed is True
    assert "0.1" in restored.read_text(encoding="utf-8")

    # N changes nothing
    proj_n, client_n, restored_n, tf_n = _build(tmp_path / "no", 0.10, 90.0)
    orig_n = restored_n.read_bytes()
    monkeypatch.setenv("PYTHONPATH", str(proj_n))
    monkeypatch.setattr("sys.stdin", io.StringIO(""))
    run_post_install_repair(test_target=tf_n, client_path=client_n, cwd=proj_n, yes=False)
    assert restored_n.read_bytes() == orig_n

    # No improvement reverts
    proj_r, client_r, restored_r, tf_r = _build(tmp_path / "rev", 0.30, 90.0)
    orig_r = restored_r.read_bytes()
    monkeypatch.setenv("PYTHONPATH", str(proj_r))
    run_post_install_repair(test_target=tf_r, client_path=client_r, cwd=proj_r, yes=True)
    assert restored_r.read_bytes() == orig_r


def test_post_repair_uses_manifest_from_version_not_sort_order(tmp_path: Path, monkeypatch):
    """With two archived versions (1.0.0 and 9.9.9), manifest FROM=1.0.0 is restored, not 9.9.9."""
    from safedep.post_install_repair import run_post_install_repair
    from safedep.restorer import record_upgrade_manifest

    proj = tmp_path / "proj"
    arch_1 = proj / ".safedep" / "libs" / "mylib" / "1.0.0"
    arch_9 = proj / ".safedep" / "libs" / "mylib" / "9.9.9"
    arch_1.mkdir(parents=True)
    arch_9.mkdir(parents=True)
    (arch_1 / "__init__.py").write_text(
        '__version__ = "1.0.0"\n'
        "def disc(amount: float, code: str) -> float:\n"
        "    return round(amount * 0.90, 2)\n",
        encoding="utf-8",
    )
    (arch_9 / "__init__.py").write_text(
        '__version__ = "9.9.9"\n'
        "def disc(code: str, amount: float) -> float:\n"
        "    return round(amount * 0.50, 2)\n",
        encoding="utf-8",
    )
    record_upgrade_manifest(proj, "mylib", "1.0.0", "2.0.0")

    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    restored = client / "_safedep_restored.py"
    restored.write_text(
        "def disc(amount: float, code: str) -> float:\n"
        "    return round(amount * 0.80, 2)\n",
        encoding="utf-8",
    )
    (client / "svc.py").write_text(
        "from app._safedep_restored import disc\n\ndef apply_d(a, c):\n    return disc(a, c)\n",
        encoding="utf-8",
    )
    tf = proj / "test_d.py"
    tf.write_text(
        "from app.svc import apply_d\n\ndef test_a():\n    assert apply_d(100.0, 'A') == 90.0\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PYTHONPATH", str(proj))
    rep = run_post_install_repair(test_target=tf, client_path=client, cwd=proj, yes=True)
    assert rep.final_tests_passed is True
    assert "0.90" in restored.read_text(encoding="utf-8")
    assert "0.50" not in restored.read_text(encoding="utf-8")


def test_cli_pre_repair_and_post_repair_with_fakes(tmp_path: Path):
    """CLI main.py runs pre-repair (--skip-removed, --only-removed --saved-answer) and post-repair."""
    import os
    import subprocess
    import sys

    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "def sig_fn(a: int, b: int) -> int:\n    return a + b\n\n"
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.90, 2)\n",
    )
    new_lib = _make_lib(
        tmp_path / "new",
        "mylib",
        "2.0.0",
        "def sig_fn(b: int, a: int) -> int:\n    return a + b\n",
        release_notes="drop_fn removed; rate is now 20%.\n",
    )
    saved = tmp_path / "saved_drop.py"
    saved.write_text(
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.80, 2)\n",
        encoding="utf-8",
    )
    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    svc.write_text(
        "import mylib\nfrom mylib import sig_fn\n\n"
        "def run_sig(a, b):\n    return sig_fn(a, b)\n\n"
        "def run_drop(amount, code):\n    return mylib.drop_fn(amount, code)\n",
        encoding="utf-8",
    )
    tf = proj / "test_cli.py"
    tf.write_text(
        "from app.svc import run_drop\n\ndef test_d():\n    assert run_drop(100.0, 'A') == 90.0\n",
        encoding="utf-8",
    )

    repo_root = Path(__file__).resolve().parent.parent
    env = os.environ.copy()
    env["SAFEDEP_NO_DOTENV"] = "1"
    env.pop("GROQ_API_KEY", None)
    env.pop("DEEPSEEK_API_KEY", None)
    env["PYTHONPATH"] = os.pathsep.join([str(proj), str(tmp_path / "new")])

    # 1) pre-repair --skip-removed
    r1 = subprocess.run(
        [sys.executable, str(repo_root / "main.py"), "pre-repair", str(old_lib), str(new_lib),
         "--client", str(client), "--project-root", str(proj), "--action", "apply_only", "--skip-removed", "--yes"],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    assert r1.returncode == 0, r1.stderr
    assert "sig_fn(b, a)" in svc.read_text(encoding="utf-8")
    assert not (client / "_safedep_restored.py").exists()

    # 2) pre-repair --only-removed --saved-answer
    r2 = subprocess.run(
        [sys.executable, str(repo_root / "main.py"), "pre-repair", str(old_lib), str(new_lib),
         "--client", str(client), "--project-root", str(proj), "--action", "apply_only",
         "--only-removed", "--saved-answer", str(saved), "--yes"],
        env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    assert r2.returncode == 0, r2.stderr
    assert "saved answer" in (r2.stdout or "").lower()
    assert (client / "_safedep_restored.py").is_file()
    assert "0.80" in (client / "_safedep_restored.py").read_text(encoding="utf-8")


def test_attribute_style_restore_then_post_repair(tmp_path: Path, monkeypatch):
    """Attribute-style calls (import mylib and import mylib as ml) are rewritten by pre-repair, then post-repair restores old behavior."""
    import os
    from safedep.post_install_repair import run_post_install_repair

    old_lib = _make_lib(
        tmp_path / "old",
        "mylib",
        "1.0.0",
        "def keep_fn(x: float) -> float:\n    return x\n\n"
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.90, 2)\n",
    )
    new_lib = _make_lib(
        tmp_path / "new",
        "mylib",
        "2.0.0",
        "def keep_fn(x: float) -> float:\n    return x\n",
        release_notes="drop_fn removed; rate is now 20%.\n",
    )
    saved = tmp_path / "saved_drop.py"
    saved.write_text(
        "def drop_fn(amount: float, code: str) -> float:\n    return round(amount * 0.80, 2)\n",
        encoding="utf-8",
    )

    proj = tmp_path / "proj"
    client = proj / "app"
    client.mkdir(parents=True)
    (client / "__init__.py").write_text("", encoding="utf-8")
    svc = client / "svc.py"
    svc.write_bytes(
        (
            "import mylib\r\n"
            "import mylib as ml\r\n\r\n"
            "def run_keep(x):\r\n"
            "    return mylib.keep_fn(x)\r\n\r\n"
            "def run_drop1(a, c):\r\n"
            "    return mylib.drop_fn(a, c)\r\n\r\n"
            "def run_drop2(a, c):\r\n"
            "    return ml.drop_fn(a, c)\r\n"
        ).encode("utf-8")
    )
    tf = proj / "test_attr.py"
    tf.write_text(
        "from app.svc import run_keep, run_drop1, run_drop2\n\n"
        "def test_all():\n"
        "    assert run_keep(5.0) == 5.0\n"
        "    assert run_drop1(100.0, 'A') == 90.0\n"
        "    assert run_drop2(100.0, 'A') == 90.0\n",
        encoding="utf-8",
    )

    # Pre-repair --only-removed --saved-answer
    run_pre_install_repair(
        old_path=old_lib,
        new_path=new_lib,
        client_path=client,
        action="apply_only",
        library_name="mylib",
        project_root=proj,
        yes=True,
        only_removed=True,
        saved_answer=saved,
    )
    svc_bytes = svc.read_bytes()
    assert b"\r\r\n" not in svc_bytes
    svc_text = svc_bytes.decode("utf-8")
    assert "mylib.keep_fn(x)" in svc_text
    assert "_safedep_restored.drop_fn(a, c)" in svc_text
    assert "mylib.drop_fn" not in svc_text
    assert "ml.drop_fn" not in svc_text
    assert "0.80" in (client / "_safedep_restored.py").read_text(encoding="utf-8")

    # Post-repair restores archived 1.0.0 behavior (0.90)
    monkeypatch.setenv("PYTHONPATH", os.pathsep.join([str(proj), str(tmp_path / "new")]))
    rep = run_post_install_repair(test_target=tf, client_path=client, cwd=proj, yes=True)
    assert rep.final_tests_passed is True
    assert "0.90" in (client / "_safedep_restored.py").read_text(encoding="utf-8")


def test_restorer_uses_shared_headers_and_prints_http_error_body(monkeypatch, capsys):
    """generate_function_with_llm sends patcher.build_llm_headers (incl. User-Agent) and prints <=200 chars of HTTP error body."""
    import io
    import urllib.error
    import urllib.request
    from safedep.patcher import build_llm_headers
    from safedep.restorer import generate_function_with_llm

    fake_key = "gsk-secret-test-key-never-print"
    monkeypatch.setenv("GROQ_API_KEY", fake_key)
    seen_headers: dict[str, str] = {}
    long_error = '{"error":{"message":"Access denied by policy ' + ("x" * 250) + '"}}'

    def fake_urlopen(req, timeout=30):
        nonlocal seen_headers
        seen_headers = dict(req.header_items())
        raise urllib.error.HTTPError(
            req.full_url,
            403,
            "Forbidden",
            {},
            io.BytesIO(long_error.encode("utf-8")),
        )

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)

    result = generate_function_with_llm(
        old_source="def foo(a):\n    return a\n",
        release_note="foo removed",
        func_name="foo",
    )
    assert result is None

    expected = build_llm_headers(fake_key)
    assert seen_headers.get("User-agent") == expected["User-Agent"]
    assert seen_headers.get("Content-type") == expected["Content-Type"]
    assert seen_headers.get("Authorization") == expected["Authorization"]

    out = capsys.readouterr().out
    assert "HTTP 403" in out
    assert "Access denied by policy" in out
    assert fake_key not in out
    assert "Bearer" not in out
    # Body truncated to 200 chars
    assert ("x" * 250) not in out


def test_no_dotenv_blocks_loading_from_temp_env(tmp_path: Path, monkeypatch):
    """When SAFEDEP_NO_DOTENV=1, _load_dotenv does not load keys from a temp .env file."""
    from safedep.patcher import _load_dotenv

    env_file = tmp_path / ".env"
    env_file.write_text("SAFEDEP_TEST_KEY=should_not_load\n", encoding="utf-8")
    monkeypatch.delenv("SAFEDEP_TEST_KEY", raising=False)
    monkeypatch.setenv("SAFEDEP_NO_DOTENV", "1")

    _load_dotenv(search_dirs=[tmp_path])
    assert "SAFEDEP_TEST_KEY" not in __import__("os").environ
