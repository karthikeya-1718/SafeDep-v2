"""Tests for ml.run_ml."""

import csv
from pathlib import Path

from ml.features import FEATURE_NAMES
from ml.run_ml import compute_metrics, evaluate_pipeline, load_dataset


def _write_csv(path: Path, rows: list[dict]) -> None:
    cols = list(rows[0].keys())
    with path.open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def test_load_and_evaluate_synthetic_smoke(tmp_path: Path):
    # Minimal 10-group dataset (2 rows per group) to verify GroupKFold(5) and artifacts.
    syn_rows = []
    for g in range(10):
        for label in (0, 1):
            row = {"seed_id": f"s{g}", "func_name": f"f{g}", "mutation_kind": "k"}
            for name in FEATURE_NAMES:
                row[name] = 0
            row["lines_changed"] = 2 if label else 1
            row["changed_ast_nodes"] = 6 if label else 2
            row["constants_changed"] = 2 if label else (2 if g % 3 == 0 else 0)
            row["operators_changed"] = 0 if label else (2 if g % 4 == 0 else 0)
            row["change_reaches_return"] = 1 if label or g % 2 == 0 else 0
            row["size_ratio"] = 1.0 + (0.1 * label)
            row["changed"] = label
            syn_rows.append(row)

    real_rows = syn_rows[:4]
    syn_csv = tmp_path / "synthetic.csv"
    real_csv = tmp_path / "real.csv"
    out_dir = tmp_path / "out"
    _write_csv(syn_csv, syn_rows)
    _write_csv(real_csv, real_rows)

    X, y, groups = load_dataset(syn_csv, group_col="seed_id")
    assert X.shape == (20, len(FEATURE_NAMES))
    assert len(set(groups)) == 10

    summary = evaluate_pipeline(syn_csv, real_csv, out_dir=out_dir)
    assert (out_dir / "model.joblib").is_file()
    assert (out_dir / "feature_importance.png").is_file()
    assert (out_dir / "summary.md").is_file()
    assert summary["best_name"] in ("Logistic Regression (scaled)", "Random Forest")
    md = (out_dir / "summary.md").read_text(encoding="utf-8")
    assert "Limits" in md
    assert "Confusion Matrices" in md
    assert "Permutation Importance" in md


def test_compute_metrics_keys():
    import numpy as np

    y = np.array([0, 0, 1, 1])
    y_pred = np.array([0, 1, 1, 1])
    y_score = np.array([0.1, 0.6, 0.8, 0.9])
    m = compute_metrics(y, y_pred, y_score)
    for k in ("precision", "recall", "f1", "accuracy", "pr_auc", "cm"):
        assert k in m
    assert m["cm"] == [[1, 1], [0, 2]]
