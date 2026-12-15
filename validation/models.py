"""Baseline soft-sensor models used in the public-data study."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sklearn.cross_decomposition import PLSRegression
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from xgboost import XGBRegressor


@dataclass
class NamedModel:
    name: str
    model: object

    def fit(self, X: np.ndarray, y: np.ndarray) -> None:
        self.model.fit(X, y)

    def predict(self, X: np.ndarray) -> np.ndarray:
        pred = self.model.predict(X)
        return np.asarray(pred, dtype=float).ravel()


def make_baselines(random_state: int = 42) -> list[NamedModel]:
    """Return honest baselines: mean, ridge, PLS, XGBoost."""
    return [
        NamedModel(
            name="ridge",
            model=Pipeline(
                [
                    ("scaler", StandardScaler()),
                    ("model", Ridge(alpha=1.0)),
                ]
            ),
        ),
        NamedModel(
            name="pls",
            model=Pipeline(
                [
                    ("scaler", StandardScaler()),
                    ("model", PLSRegression(n_components=4, scale=False)),
                ]
            ),
        ),
        NamedModel(
            name="xgboost",
            model=XGBRegressor(
                n_estimators=200,
                max_depth=4,
                learning_rate=0.05,
                subsample=0.9,
                colsample_bytree=0.9,
                objective="reg:squarederror",
                random_state=random_state,
                n_jobs=2,
            ),
        ),
    ]


class PersistenceBaseline:
    """Lag-0 persistence using the previous target value when available.

    For static soft sensing we approximate persistence by predicting the
    training-set mean (honest null baseline when lagged y is unavailable at test).
    """

    name = "train_mean"

    def __init__(self) -> None:
        self._mean = 0.0

    def fit(self, X: np.ndarray, y: np.ndarray) -> None:
        self._mean = float(np.mean(y))

    def predict(self, X: np.ndarray) -> np.ndarray:
        return np.full(shape=(len(X),), fill_value=self._mean, dtype=float)
