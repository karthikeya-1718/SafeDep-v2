# ML Drift Predictor Summary

## Dataset Sizes
- **Synthetic (CV, GroupKFold(5) by `seed_id`)**: 848 rows across 50 seeds (386 changed, 462 unchanged)
- **Real PyPI test set (held-out, evaluated once)**: 9 rows (2 changed, 7 unchanged)

Selected model by CV F1: **Random Forest** (saved to `ml/out/model.joblib`).

## Results (5-fold GroupKFold CV on Synthetic Data, positive = changed)

| Model / Baseline | Precision | Recall | F1 | Accuracy | PR-AUC |
| --- | ---: | ---: | ---: | ---: | ---: |
| Logistic Regression (scaled) | 0.854 | 0.909 | 0.881 | 0.888 | 0.885 |
| Random Forest | 0.922 | 0.889 | 0.905 | 0.915 | 0.934 |
| Baseline: flag all | 0.455 | 1.000 | 0.626 | 0.455 | 0.455 |
| Baseline: const or op changed | 0.349 | 0.308 | 0.327 | 0.423 | 0.422 |
| Baseline: reaches return | 0.407 | 0.666 | 0.505 | 0.406 | 0.423 |

**Baseline comparison:** The selected model (Random Forest) beats all three baselines on both CV F1 and CV PR-AUC.

## Confusion Matrices (rows = actual [0, 1], cols = predicted [0, 1])

- **Logistic Regression (scaled)**: `[[TN=402, FP=60], [FN=35, TP=351]]`
- **Random Forest**: `[[TN=433, FP=29], [FN=43, TP=343]]`
- **Baseline: flag all**: `[[TN=0, FP=462], [FN=0, TP=386]]`
- **Baseline: const or op changed**: `[[TN=240, FP=222], [FN=267, TP=119]]`
- **Baseline: reaches return**: `[[TN=87, FP=375], [FN=129, TP=257]]`

## Real PyPI Test Set (evaluated once, n=9)
- Class counts: changed=2, unchanged=7
- **Logistic Regression (scaled)**: 5/9 correct (TN=5, FP=2, FN=2, TP=0)
- **Random Forest**: 5/9 correct (TN=5, FP=2, FN=2, TP=0)
- **Baseline: flag all**: 2/9 correct (TN=0, FP=7, FN=0, TP=2)
- **Baseline: const or op changed**: 4/9 correct (TN=2, FP=5, FN=0, TP=2)
- **Baseline: reaches return**: 5/9 correct (TN=3, FP=4, FN=0, TP=2)

## Permutation Importance (Random Forest, mean ± std F1 drop across 5 folds)

| Feature | Mean Importance | Std |
| --- | ---: | ---: |
| `size_ratio` | 0.3873 | 0.0137 |
| `lines_changed` | 0.0671 | 0.0090 |
| `changed_ast_nodes` | 0.0336 | 0.0151 |
| `comparisons_changed` | 0.0103 | 0.0135 |
| `constants_changed` | 0.0086 | 0.0035 |
| `control_flow_changed` | 0.0072 | 0.0135 |
| `return_changed` | 0.0071 | 0.0092 |
| `change_reaches_return` | 0.0044 | 0.0135 |
| `operators_changed` | -0.0001 | 0.0086 |
| `calls_removed` | -0.0005 | 0.0013 |
| `calls_added` | -0.0005 | 0.0006 |

![Feature Importance](feature_importance.png)

## Limits
- Trained on synthetic mutations only, so scores partly reflect our generator.
- "Unchanged" means no difference on tested inputs, not proof of equivalence.
- The real test set is tiny (fewer than 20 usable functions from `eval/pairs.json`).
- Only self-contained module-level functions are supported.
- Not yet wired into SafeDep.
