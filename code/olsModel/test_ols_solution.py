"""Apply a saved Statsmodels OLS model to test_data.csv and store predictions.

The model must be saved with `results.save("currentOlsSolution.pkl")`.
Only load model files from a trusted source, because they are pickle files.

Example:
    python test_ols_solution.py currentOlsSolution.pkl test_data.csv
"""
import argparse
from pathlib import Path

import pandas as pd
import statsmodels.api as sm

TARGET = "burned"


def predict(model, data):
    """Predict with the columns the model was trained on."""
    inputs = sm.add_constant(data.drop(columns=TARGET), has_constant="add")
    names = model.model.exog_names
    missing = set(names) - set(inputs.columns)
    if missing:
        raise ValueError(f"Test data lacks model inputs: {sorted(missing)}")
    return model.predict(inputs[names])


def main():
    parser = argparse.ArgumentParser(description="Test the OLS model")
    parser.add_argument("model", type=Path)
    parser.add_argument("test_data", type=Path)
    parser.add_argument("--output", type=Path, default=Path("ols_predictions.csv"))
    args = parser.parse_args()

    data = pd.read_csv(args.test_data)
    prediction = predict(sm.load(str(args.model)), data)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({TARGET: data[TARGET], "prediction": prediction}).to_csv(args.output, index=False)
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
