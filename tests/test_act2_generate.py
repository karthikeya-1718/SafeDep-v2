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
