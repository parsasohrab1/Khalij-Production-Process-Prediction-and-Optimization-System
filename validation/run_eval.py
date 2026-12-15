#!/usr/bin/env python3
"""One-command maturity level 5 soft-sensor evaluation on public process data.

Usage (from repo root):
    python -m validation.run_eval
    # or
    python validation/run_eval.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation.conformal import (  # noqa: E402
    empirical_coverage,
    fit_split_conformal,
    mean_interval_width,
)
from validation.data_io import (  # noqa: E402
    add_lag_features,
    load_debutanizer,
    load_manifest,
    load_sru,
    temporal_split,
)
from validation.metrics_ext import summarize  # noqa: E402
from validation.models import PersistenceBaseline, make_baselines  # noqa: E402

OUT_DIR = ROOT / "validation" / "outputs"
FIG_DIR = OUT_DIR / "figures"
RESULTS_PATH = OUT_DIR / "results.json"
ALPHA = 0.1  # nominal 90% intervals
N_LAGS = 12  # lagged process inputs only (no y-lags); soft-sensor style
SEED = 42
N_BOOT = 500


def bootstrap_metric_ci(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    *,
    metric: str = "rmse",
    n_boot: int = N_BOOT,
    seed: int = SEED,
) -> dict[str, float]:
    """Percentile bootstrap CI for a point metric (honest uncertainty)."""
    rng = np.random.default_rng(seed)
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    n = len(y_true)
    stats = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        s = summarize(y_true[idx], y_pred[idx])
        stats.append(s[metric])
    arr = np.asarray(stats, dtype=float)
    return {
        "mean": float(np.mean(arr)),
        "ci95_low": float(np.quantile(arr, 0.025)),
        "ci95_high": float(np.quantile(arr, 0.975)),
        "n_boot": int(n_boot),
    }


def _evaluate_unit(
    *,
    unit_id: str,
    X: np.ndarray,
    y: np.ndarray,
    feature_names: list[str],
    target_name: str,
) -> dict:
    X_f, y_f = add_lag_features(X, y, n_lags=N_LAGS)
    splits = temporal_split(X_f, y_f, train_frac=0.6, cal_frac=0.2)
    X_tr, y_tr = splits["train"]
    X_cal, y_cal = splits["cal"]
    X_te, y_te = splits["test"]

    models = [PersistenceBaseline()] + make_baselines(random_state=SEED)
    model_rows: dict[str, dict] = {}
    best_name = None
    best_rmse = float("inf")
    preds_test: dict[str, np.ndarray] = {}
    intervals: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    for model in models:
        model.fit(X_tr, y_tr)
        y_hat_cal = model.predict(X_cal)
        y_hat_te = model.predict(X_te)
        preds_test[model.name] = y_hat_te
        point = summarize(y_te, y_hat_te)
        conf = fit_split_conformal(y_cal, y_hat_cal, alpha=ALPHA)
        lo, hi = conf.predict_intervals(y_hat_te)
        intervals[model.name] = (lo, hi)
        cov = empirical_coverage(y_te, lo, hi)
        width = mean_interval_width(lo, hi)
        row = {
            "point_metrics": point,
            "rmse_bootstrap_ci95": bootstrap_metric_ci(y_te, y_hat_te, metric="rmse"),
            "conformal": {
                "alpha": ALPHA,
                "nominal_coverage": 1.0 - ALPHA,
                "qhat": conf.qhat,
                "empirical_coverage": cov,
                "mean_interval_width": width,
                "coverage_gap": cov - (1.0 - ALPHA),
            },
        }
        model_rows[model.name] = row
        if point["rmse"] < best_rmse:
            best_rmse = point["rmse"]
            best_name = model.name

    assert best_name is not None
    lo_best, hi_best = intervals[best_name]
    return {
        "unit_id": unit_id,
        "target": target_name,
        "n_raw": int(len(y)),
        "n_after_lags": int(len(y_f)),
        "n_features_raw": int(X.shape[1]),
        "n_features_lagged": int(X_f.shape[1]),
        "n_lags": N_LAGS,
        "feature_names_raw": feature_names,
        "split": {
            "scheme": "temporal_60_20_20_no_shuffle",
            "n_train": int(len(y_tr)),
            "n_calibration": int(len(y_cal)),
            "n_test": int(len(y_te)),
        },
        "models": model_rows,
        "best_model_by_test_rmse": best_name,
        "y_test": y_te.tolist(),
        "y_hat_test_best": preds_test[best_name].tolist(),
        "interval_best": {
            "lower": lo_best.tolist(),
            "upper": hi_best.tolist(),
        },
    }


def _plot_parity(unit: dict, path: Path) -> None:
    y = np.asarray(unit["y_test"])
    yhat = np.asarray(unit["y_hat_test_best"])
    fig, ax = plt.subplots(figsize=(5.2, 5.0), dpi=150)
    ax.scatter(y, yhat, s=10, alpha=0.45, c="#1f4e79", edgecolors="none")
    lims = [float(min(y.min(), yhat.min())), float(max(y.max(), yhat.max()))]
    ax.plot(lims, lims, "--", color="#b85c38", linewidth=1.2, label="y = ŷ")
    ax.set_xlabel(f"Measured {unit['target']}")
    ax.set_ylabel(f"Predicted {unit['target']} ({unit['best_model_by_test_rmse']})")
    ax.set_title(f"{unit['unit_id']}: parity (held-out temporal test)")
    ax.legend(frameon=False)
    ax.set_aspect("equal", adjustable="box")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _plot_timeseries(unit: dict, path: Path, max_points: int = 400) -> None:
    y = np.asarray(unit["y_test"])
    yhat = np.asarray(unit["y_hat_test_best"])
    lo = np.asarray(unit["interval_best"]["lower"])
    hi = np.asarray(unit["interval_best"]["upper"])
    n = min(len(y), max_points)
    idx = np.arange(n)
    fig, ax = plt.subplots(figsize=(8.5, 3.6), dpi=150)
    ax.fill_between(idx, lo[:n], hi[:n], color="#9bb7d4", alpha=0.45, label="90% conformal band")
    ax.plot(idx, y[:n], color="#222222", linewidth=1.0, label="measured")
    ax.plot(idx, yhat[:n], color="#1f4e79", linewidth=1.0, label="soft sensor")
    ax.set_xlabel("Held-out sample index (temporal order)")
    ax.set_ylabel(unit["target"])
    ax.set_title(f"{unit['unit_id']}: soft-sensor + conformal intervals")
    ax.legend(frameon=False, loc="upper right")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def _plot_model_bars(unit: dict, path: Path) -> None:
    names = list(unit["models"].keys())
    rmses = [unit["models"][n]["point_metrics"]["rmse"] for n in names]
    covs = [unit["models"][n]["conformal"]["empirical_coverage"] for n in names]
    fig, axes = plt.subplots(1, 2, figsize=(8.8, 3.6), dpi=150)
    axes[0].bar(names, rmses, color="#1f4e79")
    axes[0].set_ylabel("Test RMSE")
    axes[0].set_title(f"{unit['unit_id']}: point accuracy")
    axes[0].tick_params(axis="x", rotation=20)
    axes[1].bar(names, covs, color="#4a7c59")
    axes[1].axhline(0.9, color="#b85c38", linestyle="--", linewidth=1.2, label="nominal 90%")
    axes[1].set_ylabel("Empirical coverage")
    axes[1].set_ylim(0, 1.05)
    axes[1].set_title(f"{unit['unit_id']}: conformal coverage")
    axes[1].legend(frameon=False)
    axes[1].tick_params(axis="x", rotation=20)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def run() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    FIG_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_manifest()

    X_dc, y_dc, feats_dc = load_debutanizer()
    dc = _evaluate_unit(
        unit_id="debutanizer",
        X=X_dc,
        y=y_dc,
        feature_names=feats_dc,
        target_name="butane_content_y",
    )

    X_sru, y_sru, feats_sru = load_sru(target="SO2")
    sru = _evaluate_unit(
        unit_id="sru_external",
        X=X_sru,
        y=y_sru,
        feature_names=feats_sru,
        target_name="SO2",
    )

    _plot_parity(dc, FIG_DIR / "fig1_debutanizer_parity.png")
    _plot_timeseries(dc, FIG_DIR / "fig2_debutanizer_timeseries.png")
    _plot_model_bars(dc, FIG_DIR / "fig3_debutanizer_baselines.png")
    _plot_parity(sru, FIG_DIR / "fig4_sru_parity.png")
    _plot_timeseries(sru, FIG_DIR / "fig5_sru_timeseries.png")
    _plot_model_bars(sru, FIG_DIR / "fig6_sru_baselines.png")

    # Strip large arrays from persisted JSON (keep metrics + figure refs).
    def slim(unit: dict) -> dict:
        keep = {k: v for k, v in unit.items() if k not in {"y_test", "y_hat_test_best", "interval_best"}}
        keep["figures"] = {
            "parity": f"figures/fig{'1' if unit['unit_id']=='debutanizer' else '4'}_{'debutanizer' if unit['unit_id']=='debutanizer' else 'sru'}_parity.png",
            "timeseries": f"figures/fig{'2' if unit['unit_id']=='debutanizer' else '5'}_{'debutanizer' if unit['unit_id']=='debutanizer' else 'sru'}_timeseries.png",
            "baselines": f"figures/fig{'3' if unit['unit_id']=='debutanizer' else '6'}_{'debutanizer' if unit['unit_id']=='debutanizer' else 'sru'}_baselines.png",
        }
        return keep

    results = {
        "study": "soft_sensor_conformal_public_process",
        "maturity_level": 5,
        "generated_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "claims_boundary": {
            "includes": [
                "Offline soft-sensor prediction on public debutanizer butane content",
                "Split conformal prediction intervals with reported empirical coverage",
                "External-unit replication on public SRU SO2 soft-sensor series",
            ],
            "excludes": [
                "Plant DCS closed-loop control",
                "Client petrochemical deployment claims",
                "Polyethylene melt-index / PE grade-transition soft sensing (mutex: srmg-melt-index)",
            ],
        },
        "data_manifest": manifest,
        "protocol": {
            "lags": N_LAGS,
            "split": "temporal 60% train / 20% calibration / 20% test",
            "conformal": "split absolute-residual, alpha=0.1 (nominal 90%)",
            "baselines": ["train_mean", "ridge", "pls", "xgboost"],
            "random_seed": SEED,
        },
        "primary_debutanizer": slim(dc),
        "external_sru": slim(sru),
        "headline": {
            "debutanizer_best_model": dc["best_model_by_test_rmse"],
            "debutanizer_test_rmse": dc["models"][dc["best_model_by_test_rmse"]]["point_metrics"]["rmse"],
            "debutanizer_test_mae": dc["models"][dc["best_model_by_test_rmse"]]["point_metrics"]["mae"],
            "debutanizer_test_r2": dc["models"][dc["best_model_by_test_rmse"]]["point_metrics"]["r2"],
            "debutanizer_rmse_ci95": dc["models"][dc["best_model_by_test_rmse"]]["rmse_bootstrap_ci95"],
            "debutanizer_coverage": dc["models"][dc["best_model_by_test_rmse"]]["conformal"]["empirical_coverage"],
            "debutanizer_mean_width": dc["models"][dc["best_model_by_test_rmse"]]["conformal"]["mean_interval_width"],
            "sru_best_model": sru["best_model_by_test_rmse"],
            "sru_test_rmse": sru["models"][sru["best_model_by_test_rmse"]]["point_metrics"]["rmse"],
            "sru_test_r2": sru["models"][sru["best_model_by_test_rmse"]]["point_metrics"]["r2"],
            "sru_rmse_ci95": sru["models"][sru["best_model_by_test_rmse"]]["rmse_bootstrap_ci95"],
            "sru_coverage": sru["models"][sru["best_model_by_test_rmse"]]["conformal"]["empirical_coverage"],
        },
    }

    RESULTS_PATH.write_text(json.dumps(results, indent=2), encoding="utf-8")
    # Convenience copy at repo-standard path for the manuscript pack.
    (ROOT / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    return results


def main() -> int:
    results = run()
    h = results["headline"]
    print("maturity level 5 soft-sensor evaluation complete")
    print(
        f"debutanizer best={h['debutanizer_best_model']} "
        f"RMSE={h['debutanizer_test_rmse']:.4f} R2={h['debutanizer_test_r2']:.4f} "
        f"coverage={h['debutanizer_coverage']:.3f}"
    )
    print(
        f"sru external best={h['sru_best_model']} "
        f"RMSE={h['sru_test_rmse']:.4f} R2={h['sru_test_r2']:.4f} "
        f"coverage={h['sru_coverage']:.3f}"
    )
    print(f"wrote {RESULTS_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
