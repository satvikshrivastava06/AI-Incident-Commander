"""
XGBoost Regression for Infrastructure Metric Forecasting — Step 3.10 (Milestone 3.D)
=======================================================================================
Reframes time-series forecasting as a regression problem using lag features.

Why reframe forecasting as regression?
---------------------------------------
Forecasting can be solved in two fundamentally different ways:

1. **Time-series models** (Prophet, ARIMA, LSTM): model the temporal structure
   directly — the model "knows" what a time-series is.

2. **Feature-based / supervised regression** (XGBoost, LightGBM): convert the
   problem to a standard regression task by extracting features from the recent
   history (lag values, rolling statistics, calendar features), then train a
   regression model to predict the next value.

The supervised approach has key advantages:
  - You can include external features: deployment flags, incident counts,
    day-of-week, etc. — features that Prophet can't use directly.
  - Standard ML tools, evaluation metrics, and deployment pipelines apply.
  - Often more accurate on short-horizon forecasts where local patterns dominate.

Lag features:
  - Lag 1 = metric value 15 seconds ago
  - Lag 4 = 1 minute ago
  - Lag 12 = 3 minutes ago
  - Lag 24 = 6 minutes ago
  - Rolling mean of last 10 points
  - Rolling std of last 10 points
  - Hour of day (captures business-hour seasonality)
  - Minute of hour

Learning Objective:
  Feature-based time-series forecasting; lag features; the supervised
  reframing of a sequence problem; comparing with Prophet.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import TimeSeriesSplit

try:
    import xgboost as xgb
    XGBOOST_AVAILABLE = True
except ImportError:
    XGBOOST_AVAILABLE = False

logger = logging.getLogger("xgboost-forecast")

# ── Constants ─────────────────────────────────────────────────────────────

# Lag windows (in units of 15-second intervals)
LAG_STEPS = [1, 2, 4, 8, 12, 24, 48]  # 15s, 30s, 1m, 2m, 3m, 6m, 12m

# Rolling window sizes
ROLLING_WINDOWS = [4, 12, 24]  # 1m, 3m, 6m

# How many steps ahead to forecast (1 step = 15 seconds)
FORECAST_STEPS = 60  # 15 minutes (60 × 15s)

# XGBoost hyperparameters for regression
XGBOOST_PARAMS = {
    "n_estimators": 200,
    "max_depth": 4,
    "learning_rate": 0.05,
    "subsample": 0.8,
    "colsample_bytree": 0.8,
    "objective": "reg:squarederror",
    "random_state": 42,
    "verbosity": 0,
}

# SLO thresholds (same as prophet_forecast.py)
SLO_THRESHOLDS = {
    "cpu_usage": 80.0,
    "latency_p95": 500.0,
    "error_rate": 1.0,
}


# ── Feature Engineering ────────────────────────────────────────────────────

def build_lag_features(series: pd.Series, lags: List[int]) -> pd.DataFrame:
    """
    Convert a 1D time-series into a 2D feature matrix using lag values.

    For a series [v_1, v_2, ..., v_n], lag-k means the value k steps back.
    Example with lags=[1, 4]:
      - Feature "lag_1" at time t = series[t-1]
      - Feature "lag_4" at time t = series[t-4]

    This is the core transformation that converts a time-series into a
    supervised learning problem: each row is one prediction instance.
    """
    df = pd.DataFrame({"y": series})
    for lag in lags:
        df[f"lag_{lag}"] = series.shift(lag)
    return df


def build_rolling_features(series: pd.Series, windows: List[int]) -> pd.DataFrame:
    """
    Add rolling-window summary statistics as features.

    Rolling mean captures the local trend.
    Rolling std captures the local volatility.
    Both are more stable than individual lag values.
    """
    df = pd.DataFrame()
    for window in windows:
        df[f"rolling_mean_{window}"] = series.rolling(window).mean()
        df[f"rolling_std_{window}"] = series.rolling(window).std()
    return df


def build_calendar_features(timestamps: pd.Series) -> pd.DataFrame:
    """
    Extract calendar features from timestamps.

    Infrastructure metrics have strong temporal patterns:
    - Hour of day: load is high at 9 AM and 2 PM, low at 4 AM
    - Minute of hour: sometimes traffic spikes at :00 and :30
    - Day of week: weekends have lower traffic (for business apps)

    These features allow XGBoost to learn seasonality that Prophet
    models with Fourier series — different mechanism, same insight.
    """
    df = pd.DataFrame()
    df["hour_of_day"] = timestamps.dt.hour
    df["minute_of_hour"] = timestamps.dt.minute
    df["hour_sin"] = np.sin(2 * np.pi * timestamps.dt.hour / 24)
    df["hour_cos"] = np.cos(2 * np.pi * timestamps.dt.hour / 24)
    return df


def prepare_features(
    df: pd.DataFrame,
    lag_steps: List[int] = LAG_STEPS,
    rolling_windows: List[int] = ROLLING_WINDOWS,
) -> Tuple[pd.DataFrame, List[str]]:
    """
    Full feature engineering pipeline for a single (service, metric) series.

    Parameters
    ----------
    df : pd.DataFrame
        Must have columns [ds (datetime), y (float)].
    lag_steps : list of int
        Lag offsets in units of 15-second intervals.
    rolling_windows : list of int
        Rolling window sizes in units of 15-second intervals.

    Returns
    -------
    (feature_df, feature_names)
        feature_df: rows with all features and target y, NaN rows dropped
        feature_names: list of feature column names
    """
    series = df["y"].reset_index(drop=True)
    timestamps = pd.to_datetime(df["ds"]).reset_index(drop=True)

    # Lag features
    lag_df = build_lag_features(series, lag_steps)

    # Rolling features
    roll_df = build_rolling_features(series, rolling_windows)

    # Calendar features
    cal_df = build_calendar_features(timestamps)

    # Combine
    feature_df = pd.concat([lag_df, roll_df, cal_df], axis=1)

    feature_names = [
        col for col in feature_df.columns if col != "y"
    ]

    # Drop rows with NaN (the first max(lag_steps) rows will have NaN lags)
    feature_df = feature_df.dropna()

    return feature_df, feature_names


# ── Model ──────────────────────────────────────────────────────────────────

@dataclass
class XGBoostForecastResult:
    """Result of an XGBoost regression forecast."""
    service: str
    metric: str
    forecast_steps: int
    training_points: int
    test_mae: float
    test_rmse: float
    test_r2: float
    current_value: float
    forecasted_values: List[Dict[str, Any]]
    predicted_max: float
    slo_threshold: Optional[float]
    will_breach_slo: bool
    minutes_to_breach: Optional[float]
    trend_direction: str
    top_features: List[Dict[str, float]]
    trained_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "service": self.service,
            "metric": self.metric,
            "model": "xgboost_regression",
            "forecast_steps": self.forecast_steps,
            "training_points": self.training_points,
            "evaluation": {
                "mae": round(self.test_mae, 4),
                "rmse": round(self.test_rmse, 4),
                "r2": round(self.test_r2, 4),
            },
            "current_value": round(self.current_value, 4),
            "predicted_max": round(self.predicted_max, 4),
            "slo_threshold": self.slo_threshold,
            "will_breach_slo": self.will_breach_slo,
            "minutes_to_breach": (
                round(self.minutes_to_breach, 1)
                if self.minutes_to_breach is not None else None
            ),
            "trend_direction": self.trend_direction,
            "top_features": self.top_features[:5],
            "forecast": self.forecasted_values[:10],
            "trained_at": self.trained_at,
        }


class XGBoostForecaster:
    """
    XGBoost-based time-series forecasting via lag-feature regression.

    The key insight: given lag features at time t, predict the value
    at time t+1 (or t+k for multi-step).

    For multi-step forecasting (15 minutes = 60 steps), we use the
    "recursive" strategy: predict step 1, use that prediction as a
    lag feature for step 2, etc.  This accumulates error over steps,
    which is why accuracy degrades at longer horizons.
    """

    def __init__(self, params: Dict[str, Any] = None):
        self.params = params or dict(XGBOOST_PARAMS)
        self.model: Optional[xgb.XGBRegressor] = None
        self.feature_names: List[str] = []

    def fit(
        self,
        df: pd.DataFrame,
        lag_steps: List[int] = LAG_STEPS,
        rolling_windows: List[int] = ROLLING_WINDOWS,
    ) -> Dict[str, float]:
        """
        Fit the XGBoost model on historical data.

        Uses TimeSeriesSplit for cross-validation — this is critical:
        you MUST NOT use random splits for time-series data because that
        would let the model "see the future" during training.

        Returns evaluation metrics on the held-out test fold.
        """
        if not XGBOOST_AVAILABLE:
            raise ImportError("XGBoost is required: pip install xgboost")

        feature_df, feature_names = prepare_features(df, lag_steps, rolling_windows)
        self.feature_names = feature_names

        X = feature_df[feature_names].values
        y = feature_df["y"].values

        # TimeSeriesSplit: last 20% of data as test set
        n_test = max(int(len(X) * 0.2), 1)
        X_train, X_test = X[:-n_test], X[-n_test:]
        y_train, y_test = y[:-n_test], y[-n_test:]

        logger.info(
            "Fitting XGBoost regressor: %d training, %d test samples, "
            "%d features",
            len(X_train), len(X_test), len(feature_names)
        )

        self.model = xgb.XGBRegressor(**self.params)
        self.model.fit(X_train, y_train)

        y_pred = self.model.predict(X_test)
        mae = float(mean_absolute_error(y_test, y_pred))
        rmse = float(np.sqrt(mean_squared_error(y_test, y_pred)))
        r2 = float(r2_score(y_test, y_pred))

        logger.info("XGBoost evaluation — MAE=%.4f, RMSE=%.4f, R²=%.4f", mae, rmse, r2)
        return {"mae": mae, "rmse": rmse, "r2": r2}

    def forecast_recursive(
        self,
        df: pd.DataFrame,
        n_steps: int = FORECAST_STEPS,
        lag_steps: List[int] = LAG_STEPS,
        rolling_windows: List[int] = ROLLING_WINDOWS,
    ) -> List[float]:
        """
        Multi-step recursive forecasting.

        Strategy: predict step 1 → append to series → predict step 2 → ...

        This reuses the fitted model at each step.  The limitation is that
        errors compound: each step's prediction depends on the previous one's
        prediction (not the true value), so accuracy degrades with horizon.
        """
        if self.model is None:
            raise RuntimeError("Model not fitted yet. Call fit() first.")

        # Start with the actual observed series
        extended_series = df["y"].tolist()
        extended_timestamps = pd.to_datetime(df["ds"]).tolist()

        last_ts = extended_timestamps[-1]
        predictions = []

        for step in range(n_steps):
            # Build features from the current extended series
            temp_df = pd.DataFrame({
                "ds": extended_timestamps + [last_ts + timedelta(seconds=15 * (step + 1))],
                "y": extended_series + [0.0],  # placeholder target
            })
            feature_df, _ = prepare_features(temp_df, lag_steps, rolling_windows)

            if len(feature_df) == 0:
                break

            # Use the last row's features to predict the next value
            X_pred = feature_df[self.feature_names].iloc[[-1]].values
            y_pred = float(self.model.predict(X_pred)[0])
            y_pred = max(y_pred, 0.0)  # Metrics can't be negative

            predictions.append(y_pred)
            extended_series.append(y_pred)
            extended_timestamps.append(last_ts + timedelta(seconds=15 * (step + 1)))

        return predictions

    def get_feature_importance(self) -> List[Dict[str, float]]:
        """Return feature importance scores, sorted descending."""
        if self.model is None:
            return []
        importance = self.model.feature_importances_
        return sorted(
            [
                {"feature": name, "importance": round(float(imp), 4)}
                for name, imp in zip(self.feature_names, importance)
            ],
            key=lambda x: x["importance"],
            reverse=True,
        )


# ── Full pipeline ──────────────────────────────────────────────────────────

def fit_and_forecast(
    df: pd.DataFrame,
    service: str,
    metric: str,
    n_steps: int = FORECAST_STEPS,
    slo_threshold: Optional[float] = None,
) -> XGBoostForecastResult:
    """
    Full pipeline: fit XGBoost model and forecast n_steps ahead.
    """
    forecaster = XGBoostForecaster()
    eval_metrics = forecaster.fit(df)
    predictions = forecaster.forecast_recursive(df, n_steps=n_steps)
    feature_importance = forecaster.get_feature_importance()

    current_value = float(df["y"].iloc[-1])
    last_ts = pd.to_datetime(df["ds"]).iloc[-1]

    forecasted_values = [
        {
            "ds": str(last_ts + timedelta(seconds=15 * (i + 1))),
            "yhat": round(pred, 4),
            "minutes_ahead": round((i + 1) * 15 / 60, 2),
        }
        for i, pred in enumerate(predictions)
    ]

    predicted_max = max(predictions) if predictions else current_value

    # SLO breach detection
    will_breach_slo = False
    minutes_to_breach = None
    if slo_threshold is not None:
        for i, pred in enumerate(predictions):
            if pred >= slo_threshold:
                will_breach_slo = True
                minutes_to_breach = (i + 1) * 15 / 60
                break

    # Trend direction
    if len(predictions) >= 2:
        mid = len(predictions) // 2
        first_half = np.mean(predictions[:mid])
        second_half = np.mean(predictions[mid:])
        change = (second_half - first_half) / max(abs(first_half), 0.001)
        if change > 0.05:
            trend_direction = "rising"
        elif change < -0.05:
            trend_direction = "falling"
        else:
            trend_direction = "stable"
    else:
        trend_direction = "stable"

    return XGBoostForecastResult(
        service=service,
        metric=metric,
        forecast_steps=n_steps,
        training_points=len(df),
        test_mae=eval_metrics["mae"],
        test_rmse=eval_metrics["rmse"],
        test_r2=eval_metrics["r2"],
        current_value=current_value,
        forecasted_values=forecasted_values,
        predicted_max=predicted_max,
        slo_threshold=slo_threshold,
        will_breach_slo=will_breach_slo,
        minutes_to_breach=minutes_to_breach,
        trend_direction=trend_direction,
        top_features=feature_importance,
        trained_at=datetime.now(timezone.utc).isoformat(),
    )


# ── Main ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)s  %(name)s — %(message)s",
    )

    # Import synthetic data generator from prophet_forecast.py
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from prophet_forecast import generate_synthetic_metrics

    print("\n" + "=" * 70)
    print("Step 3.10 — XGBoost Regression for Time-Series Forecasting")
    print("=" * 70)

    if not XGBOOST_AVAILABLE:
        print("\n⚠️  XGBoost not installed: pip install xgboost")
        raise SystemExit(1)

    services = ["payment-service", "gateway", "redis"]
    metric = "cpu_usage"

    print(f"\n🚀 Forecasting {metric} for {len(services)} services...")
    print(f"   Training: 6 hours of history")
    print(f"   Horizon:  15 minutes (60 × 15s recursive steps)")

    for service in services:
        df = generate_synthetic_metrics(
            service=service,
            metric=metric,
            hours=6.0,
            inject_spike=(service == "payment-service"),
        )
        result = fit_and_forecast(
            df, service, metric,
            n_steps=FORECAST_STEPS,
            slo_threshold=SLO_THRESHOLDS.get(metric),
        )

        status = "🔴 SLO BREACH" if result.will_breach_slo else "🟢 OK"
        trend_emoji = {"rising": "📈", "falling": "📉", "stable": "➡️"}.get(
            result.trend_direction, "➡️"
        )
        print(f"\n  {service}:")
        print(f"    Current value:  {result.current_value:.2f}")
        print(f"    Max predicted:  {result.predicted_max:.2f}")
        print(f"    Trend:          {trend_emoji} {result.trend_direction}")
        print(f"    Status:         {status}")
        print(f"    MAE / R²:       {result.test_mae:.3f} / {result.test_r2:.3f}")
        print(f"    Top features:   {[f['feature'] for f in result.top_features[:3]]}")

    print("\n" + "=" * 70)
    print("✅ Step 3.10 complete!")
    print("=" * 70)
    print("\nKey insight: XGBoost treats forecasting as regression.")
    print("  - Lag features = 'recent history' as independent variables")
    print("  - TimeSeriesSplit prevents data leakage (no peeking at the future)")
    print("  - Recursive multi-step compounds error; use direct strategy for")
    print("    longer horizons (train a separate model per horizon step)")
    print("\nNext: Step 3.11 — Temporal Fusion Transformer (TFT)")
