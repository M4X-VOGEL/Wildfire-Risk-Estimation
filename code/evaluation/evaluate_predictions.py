"""Evaluate predictions of the ANN and OLS models with the same metrics.

Each input CSV needs the columns `burned` (0 or 1) and `prediction` (score).

Example:
    python evaluate_predictions.py ANN=ann_predictions.csv OLS=ols_predictions.csv
"""
import argparse
from pathlib import Path

import pandas as pd
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_squared_error,
    precision_score,
    recall_score,
    roc_auc_score,
)


def evaluate(actual, score, threshold=0.5):
    """Return the performance indicators for one model."""
    if actual.isna().any() or score.isna().any():
        raise ValueError("Predictions contain missing values")
    predicted = (score >= threshold).astype(int)
    tn, fp, fn, tp = confusion_matrix(actual, predicted, labels=[0, 1]).ravel()
    return {
        "accuracy": accuracy_score(actual, predicted),
        "precision": precision_score(actual, predicted, zero_division=0),
        "recall": recall_score(actual, predicted, zero_division=0),
        "f1": f1_score(actual, predicted, zero_division=0),
        "roc_auc": roc_auc_score(actual, score) if actual.nunique() == 2 else float("nan"),
        "mse": mean_squared_error(actual, score),
        "true_positives": tp,
        "false_positives": fp,
        "false_negatives": fn,
        "true_negatives": tn,
    }


def main():
    parser = argparse.ArgumentParser(description="Compare model predictions")
    parser.add_argument("predictions", nargs="+", help="NAME=FILE.csv")
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--output", type=Path, default=Path("model_comparison.csv"))
    args = parser.parse_args()

    results = {}
    for item in args.predictions:
        name, separator, path = item.partition("=")
        if not separator:
            parser.error(f"Expected NAME=FILE.csv, got {item}")
        data = pd.read_csv(path)
        results[name] = evaluate(data["burned"], data["prediction"], args.threshold)

    table = pd.DataFrame(results)
    table.index.name = "metric"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.output)
    print(table.round(4).to_string())


if __name__ == "__main__":
    main()
