"""Load public soft-sensor tables and build temporal feature matrices."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "data" / "public"


def load_manifest() -> dict:
    return json.loads((PUBLIC / "MANIFEST.json").read_text(encoding="utf-8"))


def load_debutanizer() -> tuple[np.ndarray, np.ndarray, list[str]]:
    path = PUBLIC / "debutanizer_fortuna.csv"
    if not path.exists():
        path = PUBLIC / "debutanizer_column.csv"
    df = pd.read_csv(path)
    # Support both Fortuna (u1..u7,y) and InduTS (x_1..x_7,y_1) schemas.
    if "y" in df.columns:
        feature_cols = [c for c in df.columns if c.startswith("u")]
        target = "y"
    else:
        feature_cols = [c for c in df.columns if c.startswith("x_")]
        target = "y_1"
    X = df[feature_cols].to_numpy(dtype=float)
    y = df[target].to_numpy(dtype=float)
    return X, y, feature_cols


def load_sru(target: str = "SO2") -> tuple[np.ndarray, np.ndarray, list[str]]:
    df = pd.read_csv(PUBLIC / "SRU_data.csv")
    feature_cols = [c for c in df.columns if c.startswith("x_")]
    if target not in df.columns:
        raise KeyError(f"SRU target {target} missing; columns={list(df.columns)}")
    X = df[feature_cols].to_numpy(dtype=float)
    y = df[target].to_numpy(dtype=float)
    return X, y, feature_cols


def add_lag_features(X: np.ndarray, y: np.ndarray, n_lags: int = 3) -> tuple[np.ndarray, np.ndarray]:
    """Stack contemporary inputs with lagged inputs (no lagged y — soft sensor)."""
    if n_lags <= 0:
        return X, y
    parts = [X[n_lags:]]
    for lag in range(1, n_lags + 1):
        parts.append(X[n_lags - lag : len(X) - lag])
    X_lag = np.concatenate(parts, axis=1)
    y_lag = y[n_lags:]
    return X_lag, y_lag


def temporal_split(
    X: np.ndarray,
    y: np.ndarray,
    *,
    train_frac: float = 0.6,
    cal_frac: float = 0.2,
) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """Chronological train / calibration / test split (no shuffle)."""
    n = len(X)
    n_train = int(n * train_frac)
    n_cal = int(n * cal_frac)
    n_test = n - n_train - n_cal
    if min(n_train, n_cal, n_test) < 20:
        raise ValueError(f"Split too small for n={n}: train={n_train}, cal={n_cal}, test={n_test}")
    return {
        "train": (X[:n_train], y[:n_train]),
        "cal": (X[n_train : n_train + n_cal], y[n_train : n_train + n_cal]),
        "test": (X[n_train + n_cal :], y[n_train + n_cal :]),
    }
