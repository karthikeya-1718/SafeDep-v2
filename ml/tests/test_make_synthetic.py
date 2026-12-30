"""Tests for ml.make_synthetic."""

import csv
from pathlib import Path

from ml.features import FEATURE_NAMES
from ml.make_synthetic import SEEDS, generate_candidates, generate_synthetic_csv


def test_seed_count_and_unique_ids():
    assert 45 <= len(SEEDS) <= 60
    ids = [s["seed_id"] for s in SEEDS]
    assert len(ids) == len(set(ids))
    for s in SEEDS:
        assert s["inputs"], f"{s['seed_id']} has no inputs"
        assert s["func_name"] in s["src"]


def test_candidates_diverse_and_unique():
    cands = generate_candidates(seed=42)
    assert len(cands) >= 550
    keys = {(c["old_src"], c["new_src"]) for c in cands}
    assert len(keys) == len(cands)
    kinds = {c["mutation_kind"] for c in cands}
    assert "const_equiv" in kinds
    assert "invert_if_else" in kinds
    assert "swap_args_or_operands" in kinds
    assert "diff_var" in kinds
    assert "reorder_dependent" in kinds


def test_synthetic_csv_schema_balance_and_confounders(tmp_path: Path):
    out_csv = tmp_path / "synthetic.csv"
    rows = generate_synthetic_csv(out_csv, seed=42, max_workers=4)
    assert out_csv.is_file()
    assert len(rows) >= 500

    with out_csv.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        cols = reader.fieldnames or []
        disk_rows = list(reader)

    assert len(disk_rows) == len(rows)
    for required in ["seed_id", "func_name", *FEATURE_NAMES, "changed"]:
        assert required in cols

    n_changed = sum(int(r["changed"]) for r in disk_rows)
    n_same = len(disk_rows) - n_changed
    assert n_changed / len(disk_rows) >= 0.35
    assert n_same / len(disk_rows) >= 0.35

    # Ensure preserving cases also include constant/operator/control-flow changes.
    pres_with_coc = sum(
        1
        for r in disk_rows
        if int(r["changed"]) == 0
        and (
            int(r["constants_changed"]) > 0
            or int(r["operators_changed"]) > 0
            or int(r["control_flow_changed"]) > 0
        )
    )
    assert pres_with_coc >= 20

    # Ensure changing cases also include ones with zero constant/operator changes.
    chg_no_co = sum(
        1
        for r in disk_rows
        if int(r["changed"]) == 1
        and int(r["constants_changed"]) == 0
        and int(r["operators_changed"]) == 0
    )
    assert chg_no_co >= 20
