"""Split conformal prediction intervals for regression residuals."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class ConformalInterval:
    """Absolute-residual split conformal band at a stated nominal coverage."""

    qhat: float
    alpha: float

    def predict_intervals(self, y_hat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        lower = y_hat - self.qhat
        upper = y_hat + self.qhat
        return lower, upper


def fit_split_conformal(
    y_cal: np.ndarray,
    y_hat_cal: np.ndarray,
    *,
    alpha: float = 0.1,
) -> ConformalInterval:
    """Fit split conformal threshold from calibration residuals.

    Uses the finite-sample corrected quantile for absolute residuals
    (Vovk et al. inductive conformal prediction for regression).
    """
    residuals = np.abs(np.asarray(y_cal, dtype=float) - np.asarray(y_hat_cal, dtype=float))
    n = len(residuals)
    if n < 2:
        raise ValueError("Need at least 2 calibration points for split conformal.")
    level = np.ceil((n + 1) * (1 - alpha)) / n
    level = min(1.0, float(level))
    qhat = float(np.quantile(residuals, level, method="higher"))
    return ConformalInterval(qhat=qhat, alpha=alpha)


def empirical_coverage(y_true: np.ndarray, lower: np.ndarray, upper: np.ndarray) -> float:
    y_true = np.asarray(y_true, dtype=float)
    inside = (y_true >= lower) & (y_true <= upper)
    return float(np.mean(inside))


def mean_interval_width(lower: np.ndarray, upper: np.ndarray) -> float:
    return float(np.mean(np.asarray(upper) - np.asarray(lower)))
