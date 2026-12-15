"""Unit tests for public soft-sensor validation (maturity level 5 path)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from validation.conformal import empirical_coverage, fit_split_conformal  # noqa: E402
from validation.data_io import add_lag_features, load_debutanizer, load_sru, temporal_split  # noqa: E402
from validation.metrics_ext import summarize  # noqa: E402


def test_debutanizer_loads() -> None:
    X, y, feats = load_debutanizer()
    assert X.shape[0] == y.shape[0] == 2394
    assert X.shape[1] == 7
    assert len(feats) == 7
    assert np.isfinite(X).all() and np.isfinite(y).all()


def test_sru_loads() -> None:
    X, y, feats = load_sru("SO2")
    assert X.shape[0] == y.shape[0] >= 10000
    assert X.shape[1] == 5
    assert len(feats) == 5


def test_temporal_split_no_shuffle_order() -> None:
    X = np.arange(100).reshape(-1, 1).astype(float)
    y = np.arange(100).astype(float)
    splits = temporal_split(X, y, train_frac=0.6, cal_frac=0.2)
    assert splits["train"][1][0] == 0.0
    assert splits["cal"][1][0] == 60.0
    assert splits["test"][1][0] == 80.0


def test_lag_features_shape() -> None:
    X = np.random.default_rng(0).normal(size=(50, 3))
    y = np.random.default_rng(1).normal(size=50)
    X2, y2 = add_lag_features(X, y, n_lags=2)
    assert X2.shape == (48, 9)
    assert y2.shape == (48,)


def test_split_conformal_covers_calibration_style() -> None:
    rng = np.random.default_rng(0)
    y = rng.normal(size=200)
    yhat = y + rng.normal(scale=0.2, size=200)
    conf = fit_split_conformal(y[:100], yhat[:100], alpha=0.1)
    lo, hi = conf.predict_intervals(yhat[100:])
    cov = empirical_coverage(y[100:], lo, hi)
    # With matched noise, coverage should be near nominal; allow slack.
    assert 0.75 <= cov <= 1.0
    assert conf.qhat > 0


def test_summarize_metrics() -> None:
    y = np.array([1.0, 2.0, 3.0])
    pred = np.array([1.0, 2.0, 4.0])
    m = summarize(y, pred)
    assert m["mae"] > 0 and m["rmse"] > 0
    assert m["n"] == 3


def test_manifest_exists() -> None:
    path = ROOT / "data" / "public" / "MANIFEST.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "datasets" in data
    assert data["explicit_non_overlap"]


if __name__ == "__main__":
    test_debutanizer_loads()
    test_sru_loads()
    test_temporal_split_no_shuffle_order()
    test_lag_features_shape()
    test_split_conformal_covers_calibration_style()
    test_summarize_metrics()
    test_manifest_exists()
    print("all soft-sensor validation tests passed")
