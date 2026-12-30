"""Tests for ml.make_real."""

import json
from pathlib import Path

from ml.make_real import (
    _candidate_id,
    build_real_csv_from_candidates,
    discover_in_dirs,
    parse_spec_from_dir,
)


def test_parse_spec_from_dir():
    assert parse_spec_from_dir("eval/cache/Werkzeug-2.0.3/werkzeug") == (
        "Werkzeug",
        "2.0.3",
        "werkzeug",
    )
    assert parse_spec_from_dir("eval/cache/more_itertools-8.14.0/more_itertools") == (
        "more_itertools",
        "8.14.0",
        "more_itertools",
    )
    assert parse_spec_from_dir("eval/cache/attrs-21.4.0/attr") == (
        "attrs",
        "21.4.0",
        "attr",
    )


def test_discover_in_dirs_filters_and_records_skips(tmp_path: Path):
    old_dir = tmp_path / "old"
    new_dir = tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()

    (old_dir / "mod.py").write_text(
        '''
RATE = 0.1

def good(x):
    """Old doc."""
    return x * RATE

def doc_only(x):
    """Old doc."""
    return x + 1

def sig_diff(x, y):
    return x + y

def touches_io(path):
    return open(path).read()

def uses_global(x):
    global RATE
    return x

def has_external(x):
    return helper_missing(x)
''',
        encoding="utf-8",
    )
    (new_dir / "mod.py").write_text(
        '''
RATE = 0.2

def good(x):
    """New doc."""
    return x * RATE

def doc_only(x):
    """New doc."""
    return x + 1

def sig_diff(x):
    return x + 1

def touches_io(path):
    return open(path).read() + "x"

def uses_global(x):
    global RATE
    return x + 1

def has_external(x):
    return helper_missing(x) + 1
''',
        encoding="utf-8",
    )

    cands, skips = discover_in_dirs("demo_pair", "demo", old_dir, new_dir)
    names = [c["func_name"] for c in cands]
    assert names == ["good"]

    skip_map = {s["func_name"]: s["reason"] for s in skips}
    assert "touches_io" in skip_map
    assert "uses_global" in skip_map
    assert "has_external" in skip_map
    assert "doc_only" not in skip_map  # normalized body unchanged
    assert "sig_diff" not in skip_map  # signature differs


def test_build_real_csv_from_candidates(tmp_path: Path):
    old_dir = tmp_path / "old"
    new_dir = tmp_path / "new"
    old_dir.mkdir()
    new_dir.mkdir()
    (old_dir / "m.py").write_text("def add1(x):\n    return x + 1\n", encoding="utf-8")
    (new_dir / "m.py").write_text("def add1(x):\n    return x + 2\n", encoding="utf-8")

    cands, skips = discover_in_dirs("p1", "pkg", old_dir, new_dir)
    assert len(cands) == 1
    cid = _candidate_id(cands[0])

    inputs_file = tmp_path / "real_inputs.json"
    inputs_file.write_text(
        json.dumps({cid: {"inputs": [{"args": [1]}, {"args": [5]}]}}),
        encoding="utf-8",
    )
    out_csv = tmp_path / "real.csv"
    rows, all_skips = build_real_csv_from_candidates(
        cands, skips, inputs_file, out_csv, skips_json=tmp_path / "skips.json"
    )
    assert len(rows) == 1
    assert rows[0]["changed"] == 1
    assert out_csv.is_file()
    assert isinstance(all_skips, list)
