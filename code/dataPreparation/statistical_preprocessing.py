"""Clean and normalize wildfire data and store it as joint_data_collection.csv.

Input:  one or more .npy files shaped [layer, X, Y]. Layer 0 is the target
        (1 = burned, 0 = not burned), all other layers are input variables.
Output: one CSV row per pixel, plus a JSON file with the scaling parameters.

Example:
    python statistical_preprocessing.py madrid.npy athens.npy \
        --layers ndvi soil_moisture land_cover --categorical land_cover
"""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

TARGET = "burned"


def array_to_frame(array, layers):
    """Turn an array [layer, X, Y] into a table with one row per pixel."""
    if array.ndim != 3:
        raise ValueError(f"Expected an array [layer, X, Y], got shape {array.shape}")
    if array.shape[0] != len(layers) + 1:
        raise ValueError(
            f"Array has {array.shape[0]} layers, expected the target plus {len(layers)} inputs"
        )
    return pd.DataFrame(array.reshape(array.shape[0], -1).T, columns=[TARGET, *layers])


def drop_invalid(frame):
    """Remove pixels with missing or infinite values."""
    frame = frame.replace([np.inf, -np.inf], np.nan).dropna()
    if not frame[TARGET].isin([0, 1]).all():
        raise ValueError("Layer 0 must only contain 0 and 1")
    return frame


def drop_outliers(frame, columns, factor):
    """Remove pixels further than factor * IQR outside the quartiles."""
    q1, q3 = frame[columns].quantile(0.25), frame[columns].quantile(0.75)
    iqr = q3 - q1
    # An IQR of 0 (e.g. mostly zero precipitation) would flag every other value.
    checked = iqr.index[iqr > 0]
    low, high = q1 - factor * iqr, q3 + factor * iqr
    values = frame[checked]
    inside = ((values >= low[checked]) & (values <= high[checked])).all(axis=1)
    return frame[inside]


def normalize(frame, columns):
    """Scale columns to [0, 1] and return the scaling parameters."""
    low, high = frame[columns].min(), frame[columns].max()
    span = (high - low).replace(0, 1)  # constant columns become 0
    frame = frame.copy()
    frame[columns] = (frame[columns] - low) / span
    scaling = {c: {"min": float(low[c]), "max": float(high[c])} for c in columns}
    return frame, scaling


def preprocess(frame, categorical=(), iqr_factor=3.0, max_rows=None, seed=42):
    """Run all cleaning steps and return the table and scaling parameters."""
    numeric = [c for c in frame.columns if c != TARGET and c not in categorical]

    def report(step, data):
        print(f"{step:<22}{len(data):>12} rows, {int(data[TARGET].sum()):>10} burned")

    report("input", frame)
    frame = drop_invalid(frame)
    report("invalid removed", frame)
    frame = drop_outliers(frame, numeric, iqr_factor)
    report("outliers removed", frame)
    if max_rows and len(frame) > max_rows:
        frame = frame.sample(max_rows, random_state=seed)
        report("sampled", frame)
    if frame.empty:
        raise ValueError("No rows left after cleaning")

    frame, scaling = normalize(frame, numeric)
    frame[TARGET] = frame[TARGET].astype(int)
    for column in categorical:
        frame[column] = frame[column].astype(int)
    # Drop the first class: a full set of dummies would be collinear with the OLS constant.
    frame = pd.get_dummies(frame, columns=list(categorical), dtype=int, drop_first=True)
    return frame.reset_index(drop=True), scaling


def main():
    parser = argparse.ArgumentParser(description="Create joint_data_collection.csv")
    parser.add_argument("inputs", nargs="+", type=Path, help=".npy files [layer, X, Y]")
    parser.add_argument("--layers", nargs="+", required=True, help="names of layers 1..n")
    parser.add_argument("--categorical", nargs="*", default=[], help="layers with class codes")
    parser.add_argument("--iqr-factor", type=float, default=3.0)
    parser.add_argument("--max-rows", type=int, help="random sample size to limit the file size")
    parser.add_argument("--output", type=Path, default=Path("joint_data_collection.csv"))
    args = parser.parse_args()

    unknown = set(args.categorical) - set(args.layers)
    if unknown:
        parser.error(f"--categorical contains unknown layers: {sorted(unknown)}")

    frame = pd.concat(
        [array_to_frame(np.load(path), args.layers) for path in args.inputs], ignore_index=True
    )
    frame, scaling = preprocess(frame, args.categorical, args.iqr_factor, args.max_rows)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(args.output, index=False)
    args.output.with_name("scaling_parameters.json").write_text(json.dumps(scaling, indent=2))
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
