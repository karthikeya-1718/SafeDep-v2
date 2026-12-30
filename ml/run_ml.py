"""End-to-end ML drift predictor pipeline: rebuild data, train, evaluate, report."""

from __future__ import annotations

import csv
import sys
from pathlib import Path
from typing import Any

# Allow running directly as `python ml\run_ml.py` from repo root.
REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from ml.features import FEATURE_NAMES
from ml.make_real import DEFAULT_INPUTS_PATH, DEFAULT_OUT_CSV, DEFAULT_SKIPS_JSON, build_real_dataset
from ml.make_synthetic import generate_synthetic_csv

RANDOM_STATE = 42
ML_DIR = Path(__file__).resolve().parent
DATA_DIR = ML_DIR / "data"
OUT_DIR = ML_DIR / "out"
SYN_CSV = DATA_DIR / "synthetic.csv"
REAL_CSV = DEFAULT_OUT_CSV


def load_dataset(csv_path: Path, group_col: str = "seed_id") -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with csv_path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    if not rows:
        return (
            np.empty((0, len(FEATURE_NAMES)), dtype=float),
            np.empty((0,), dtype=int),
            np.empty((0,), dtype=object),
        )
    X = np.array([[float(r[name]) for name in FEATURE_NAMES] for r in rows], dtype=float)
    y = np.array([int(r["changed"]) for r in rows], dtype=int)
    groups = np.array([r.get(group_col, "") for r in rows], dtype=object)
    return X, y, groups


def _make_models() -> dict[str, Any]:
    return {
        "Logistic Regression (scaled)": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(max_iter=1000, random_state=RANDOM_STATE)),
            ]
        ),
        "Random Forest": RandomForestClassifier(
            n_estimators=200,
            random_state=RANDOM_STATE,
            n_jobs=1,
        ),
    }


def _baseline_scores(X: np.ndarray) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    idx_const = FEATURE_NAMES.index("constants_changed")
    idx_op = FEATURE_NAMES.index("operators_changed")
    idx_reach = FEATURE_NAMES.index("change_reaches_return")

    flag_all = np.ones(len(X), dtype=int)
    const_or_op = ((X[:, idx_const] > 0) | (X[:, idx_op] > 0)).astype(int)
    reaches = (X[:, idx_reach] > 0).astype(int)

    return {
        "Baseline: flag all": (flag_all, flag_all.astype(float)),
        "Baseline: const or op changed": (const_or_op, const_or_op.astype(float)),
        "Baseline: reaches return": (reaches, reaches.astype(float)),
    }


def compute_metrics(y_true: np.ndarray, y_pred: np.ndarray, y_score: np.ndarray) -> dict[str, Any]:
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1])
    return {
        "precision": float(precision_score(y_true, y_pred, zero_division=0)),
        "recall": float(recall_score(y_true, y_pred, zero_division=0)),
        "f1": float(f1_score(y_true, y_pred, zero_division=0)),
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "pr_auc": float(average_precision_score(y_true, y_score)) if len(np.unique(y_true)) > 1 else 0.0,
        "cm": cm.tolist(),
    }


def _save_importance_plot(
    names: list[str],
    means: np.ndarray,
    stds: np.ndarray,
    model_name: str,
    out_path: Path,
) -> None:
    order = np.argsort(means)
    sorted_names = [names[i] for i in order]
    sorted_means = means[order]
    sorted_stds = stds[order]

    fig, ax = plt.subplots(figsize=(7.5, 4.5))
    y_pos = np.arange(len(sorted_names))
    ax.barh(y_pos, sorted_means, xerr=sorted_stds, color="#2f6f8f", alpha=0.9, capsize=3)
    ax.set_yticks(y_pos)
    ax.set_yticklabels(sorted_names, fontsize=9)
    ax.axvline(0.0, color="#666666", linewidth=0.8)
    ax.set_xlabel("Mean permutation importance (F1 drop on GroupKFold val folds)")
    ax.set_title(f"Feature Importance — {model_name}")
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def evaluate_pipeline(
    syn_csv: Path = SYN_CSV,
    real_csv: Path = REAL_CSV,
    out_dir: Path = OUT_DIR,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    X_syn, y_syn, groups_syn = load_dataset(syn_csv, group_col="seed_id")
    X_real, y_real, _ = load_dataset(real_csv, group_col="pair_id")

    gkf = GroupKFold(n_splits=5)
    splits = list(gkf.split(X_syn, y_syn, groups_syn))

    models = _make_models()
    model_metrics: dict[str, dict[str, Any]] = {}
    fold_importances: dict[str, list[np.ndarray]] = {}

    for name, _ in models.items():
        oof_pred = np.zeros(len(y_syn), dtype=int)
        oof_prob = np.zeros(len(y_syn), dtype=float)
        imps: list[np.ndarray] = []
        for tr_idx, va_idx in splits:
            clf = _make_models()[name]
            clf.fit(X_syn[tr_idx], y_syn[tr_idx])
            oof_pred[va_idx] = clf.predict(X_syn[va_idx])
            oof_prob[va_idx] = clf.predict_proba(X_syn[va_idx])[:, 1]
            pi = permutation_importance(
                clf,
                X_syn[va_idx],
                y_syn[va_idx],
                n_repeats=10,
                random_state=RANDOM_STATE,
                scoring="f1",
                n_jobs=1,
            )
            imps.append(pi.importances_mean)
        model_metrics[name] = compute_metrics(y_syn, oof_pred, oof_prob)
        fold_importances[name] = imps

    baseline_metrics: dict[str, dict[str, Any]] = {}
    for bname, (bpred, bscore) in _baseline_scores(X_syn).items():
        baseline_metrics[bname] = compute_metrics(y_syn, bpred, bscore)

    # Pick better model by CV F1 (deterministic tie-break).
    model_order = ["Logistic Regression (scaled)", "Random Forest"]
    best_name = max(model_order, key=lambda n: (model_metrics[n]["f1"], model_metrics[n]["pr_auc"]))

    # Fit winning model (and runner-up for raw real reporting only) on all synthetic data.
    fitted_best = _make_models()[best_name]
    fitted_best.fit(X_syn, y_syn)
    joblib.dump(
        {"model": fitted_best, "model_name": best_name, "feature_names": FEATURE_NAMES},
        out_dir / "model.joblib",
    )

    imp_matrix = np.vstack(fold_importances[best_name])
    imp_mean = imp_matrix.mean(axis=0)
    imp_std = imp_matrix.std(axis=0)
    _save_importance_plot(
        FEATURE_NAMES,
        imp_mean,
        imp_std,
        best_name,
        out_dir / "feature_importance.png",
    )

    # Single-pass evaluation on real test set (never tuned on real data).
    real_eval: dict[str, Any] = {
        "n": int(len(y_real)),
        "changed": int(y_real.sum()) if len(y_real) else 0,
        "unchanged": int((y_real == 0).sum()) if len(y_real) else 0,
        "models": {},
    }
    if len(y_real) > 0:
        for name in model_order:
            clf = fitted_best if name == best_name else _make_models()[name].fit(X_syn, y_syn)
            pred = clf.predict(X_real)
            correct = int((pred == y_real).sum())
            cm = confusion_matrix(y_real, pred, labels=[0, 1]).tolist()
            real_eval["models"][name] = {"correct": correct, "n": int(len(y_real)), "cm": cm}
        for bname, (bpred, _) in _baseline_scores(X_real).items():
            correct = int((bpred == y_real).sum())
            cm = confusion_matrix(y_real, bpred, labels=[0, 1]).tolist()
            real_eval["models"][bname] = {"correct": correct, "n": int(len(y_real)), "cm": cm}

    # Check plainly whether any baseline beats either model or the best model on F1 / PR-AUC.
    best_f1 = model_metrics[best_name]["f1"]
    best_prauc = model_metrics[best_name]["pr_auc"]
    beating_best_f1 = [b for b, m in baseline_metrics.items() if m["f1"] >= best_f1]
    beating_best_prauc = [b for b, m in baseline_metrics.items() if m["pr_auc"] >= best_prauc]
    beating_any: list[str] = []
    for mname in model_order:
        mm = model_metrics[mname]
        hits = [
            b
            for b, bm in baseline_metrics.items()
            if bm["f1"] >= mm["f1"] or bm["pr_auc"] >= mm["pr_auc"]
        ]
        if hits:
            beating_any.append(f"{mname} tied/beaten by {', '.join(hits)}")

    # Write summary.md
    syn_n = int(len(y_syn))
    syn_pos = int(y_syn.sum())
    syn_neg = syn_n - syn_pos
    syn_groups = len(set(groups_syn))

    lines = [
        "# ML Drift Predictor Summary",
        "",
        "## Dataset Sizes",
        f"- **Synthetic (CV, GroupKFold(5) by `seed_id`)**: {syn_n} rows across {syn_groups} seeds "
        f"({syn_pos} changed, {syn_neg} unchanged)",
        f"- **Real PyPI test set (held-out, evaluated once)**: {real_eval['n']} rows "
        f"({real_eval['changed']} changed, {real_eval['unchanged']} unchanged)",
        "",
        f"Selected model by CV F1: **{best_name}** (saved to `ml/out/model.joblib`).",
        "",
        "## Results (5-fold GroupKFold CV on Synthetic Data, positive = changed)",
        "",
        "| Model / Baseline | Precision | Recall | F1 | Accuracy | PR-AUC |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, m in [*model_metrics.items(), *baseline_metrics.items()]:
        lines.append(
            f"| {label} | {m['precision']:.3f} | {m['recall']:.3f} | {m['f1']:.3f} | "
            f"{m['accuracy']:.3f} | {m['pr_auc']:.3f} |"
        )
    lines.append("")
    if beating_best_f1 or beating_best_prauc:
        parts = []
        if beating_best_f1:
            parts.append("F1: " + ", ".join(beating_best_f1))
        if beating_best_prauc:
            parts.append("PR-AUC: " + ", ".join(beating_best_prauc))
        lines.append(f"**Baseline comparison:** A baseline ties or beats the best model ({'; '.join(parts)}).")
    else:
        msg = (
            f"**Baseline comparison:** The selected model ({best_name}) beats all three baselines "
            "on both CV F1 and CV PR-AUC."
        )
        if beating_any:
            msg += " Note: " + "; ".join(beating_any) + "."
        lines.append(msg)
    lines.append("")
    lines.append("## Confusion Matrices (rows = actual [0, 1], cols = predicted [0, 1])")
    lines.append("")
    for label, m in [*model_metrics.items(), *baseline_metrics.items()]:
        tn, fp = m["cm"][0]
        fn, tp = m["cm"][1]
        lines.append(f"- **{label}**: `[[TN={tn}, FP={fp}], [FN={fn}, TP={tp}]]`")
    lines.append("")
    lines.append(f"## Real PyPI Test Set (evaluated once, n={real_eval['n']})")
    lines.append(f"- Class counts: changed={real_eval['changed']}, unchanged={real_eval['unchanged']}")
    if real_eval["n"] > 0:
        for label, rm in real_eval["models"].items():
            tn, fp = rm["cm"][0]
            fn, tp = rm["cm"][1]
            lines.append(
                f"- **{label}**: {rm['correct']}/{rm['n']} correct "
                f"(TN={tn}, FP={fp}, FN={fn}, TP={tp})"
            )
    else:
        lines.append("- No usable real rows.")
    lines.append("")
    lines.append(f"## Permutation Importance ({best_name}, mean ± std F1 drop across 5 folds)")
    lines.append("")
    lines.append("| Feature | Mean Importance | Std |")
    lines.append("| --- | ---: | ---: |")
    for idx in np.argsort(-imp_mean):
        lines.append(f"| `{FEATURE_NAMES[idx]}` | {imp_mean[idx]:.4f} | {imp_std[idx]:.4f} |")
    lines.append("")
    lines.append("![Feature Importance](feature_importance.png)")
    lines.append("")
    lines.append("## Limits")
    lines.append("- Trained on synthetic mutations only, so scores partly reflect our generator.")
    lines.append("- \"Unchanged\" means no difference on tested inputs, not proof of equivalence.")
    lines.append("- The real test set is tiny (fewer than 20 usable functions from `eval/pairs.json`).")
    lines.append("- Only self-contained module-level functions are supported.")
    lines.append("- Not yet wired into SafeDep.")
    lines.append("")

    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")

    return {
        "best_name": best_name,
        "model_metrics": model_metrics,
        "baseline_metrics": baseline_metrics,
        "real_eval": real_eval,
        "synthetic_n": syn_n,
        "synthetic_changed": syn_pos,
        "synthetic_unchanged": syn_neg,
    }


def main() -> int:
    syn_rows = generate_synthetic_csv(SYN_CSV, seed=RANDOM_STATE)
    real_rows, skips = build_real_dataset(
        inputs_path=DEFAULT_INPUTS_PATH,
        out_csv=REAL_CSV,
        skips_json=DEFAULT_SKIPS_JSON,
    )
    summary = evaluate_pipeline(SYN_CSV, REAL_CSV, out_dir=OUT_DIR)

    print(
        f"Synthetic: {summary['synthetic_n']} rows "
        f"(changed={summary['synthetic_changed']}, unchanged={summary['synthetic_unchanged']})"
    )
    print(f"Real: {summary['real_eval']['n']} rows (skipped={len(skips)})")
    print(f"Best model (CV F1): {summary['best_name']}")
    print("CV Metrics:")
    for label, m in [*summary["model_metrics"].items(), *summary["baseline_metrics"].items()]:
        print(
            f"  {label:30s} P={m['precision']:.3f} R={m['recall']:.3f} "
            f"F1={m['f1']:.3f} Acc={m['accuracy']:.3f} PR-AUC={m['pr_auc']:.3f} CM={m['cm']}"
        )
    re = summary["real_eval"]
    print(f"Real once (n={re['n']}, changed={re['changed']}, unchanged={re['unchanged']}):")
    for label, rm in re["models"].items():
        print(f"  {label:30s} correct={rm['correct']}/{rm['n']} CM={rm['cm']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
