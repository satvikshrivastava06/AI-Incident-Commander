"""
Prophet Forecasting for Infrastructure Metrics — Step 3.9 (Milestone 3.D)
==========================================================================
Trains Facebook Prophet on historical CPU/memory/latency time-series data
scraped from Prometheus, then forecasts 15 minutes into the future.

Why Prophet?
------------
Prophet is designed for business time-series with:
  - Daily/weekly seasonality (traffic patterns follow business hours)
  - Trend changes (after a deployment, baseline shifts)
  - Holiday effects (can encode maintenance windows / known events)

It automatically handles:
  - Missing data (gaps in Prometheus scrapes)
  - Outliers (blips that shouldn't influence the trend)
  - Seasonality decomposition (trend + seasonality + noise)

For infrastructure monitoring, Prophet works well for:
  - Capacity planning ("will we hit 90% CPU in the next 15 minutes?")
  - SLO burn rate prediction ("will we exhaust our error budget tonight?")
  - Anomaly detection baseline ("what's normal for this time of day?")

Learning Objective:
  Trend/seasonality decomposition; forecasting basics; Prophet's
  additive model (y = trend + seasonality + noise).
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

try:
    from prophet import Prophet
    PROPHET_AVAILABLE = True
except ImportError:
    PROPHET_AVAILABLE = False

try:
    import httpx
    HTTPX_AVAILABLE = True
except ImportError:
    HTTPX_AVAILABLE = False

logger = logging.getLogger("prophet-forecast")

# ── Constants ─────────────────────────────────────────────────────────────

# How far back to fetch training data from Prometheus
HISTORY_HOURS = 6  # 6 hours of history → ~1440 data points at 15s step

# How far ahead to forecast
FORECAST_HORIZON_MINUTES = 15
FORECAST_PERIODS = FORECAST_HORIZON_MINUTES * 4  # 15s frequency → 4 per minute

# Prometheus queries for each metric
PROMETHEUS_QUERIES = {
    "cpu_usage": (
        'sum(rate(process_cpu_seconds_total[1m])) by (job) * 100'
    ),
    "latency_p95": (
        'histogram_quantile(0.95, '
        'sum(rate(http_request_duration_seconds_bucket[1m])) by (job, le)) * 1000'
    ),
    "error_rate": (
        'sum(rate(http_requests_total{status=~"5.."}[1m])) by (job) '
        '/ sum(rate(http_requests_total[1m])) by (job) * 100'
    ),
}

# SLO thresholds per metric (for burn-rate alerting)
SLO_THRESHOLDS = {
    "cpu_usage": 80.0,       # 80% CPU is a warning threshold
    "latency_p95": 500.0,    # 500ms p95 is degraded
    "error_rate": 1.0,       # 1% error rate is SLO violation
}


# ── Data structures ────────────────────────────────────────────────────────

@dataclass
class ForecastResult:
    """
    Result of a Prophet forecast for a single service and metric.
    """
    service: str
    metric: str
    forecast_horizon_minutes: int
    training_points: int
    forecasted_values: List[Dict[str, Any]]   # [{ds, yhat, yhat_lower, yhat_upper}]
    current_value: float
    predicted_max: float
    slo_threshold: Optional[float]
    will_breach_slo: bool
    minutes_to_breach: Optional[float]
    trend_direction: str           # "rising", "falling", "stable"
    seasonality_detected: bool
    model_params: Dict[str, Any]
    trained_at: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "service": self.service,
            "metric": self.metric,
            "forecast_horizon_minutes": self.forecast_horizon_minutes,
            "training_points": self.training_points,
            "current_value": round(self.current_value, 4),
            "predicted_max": round(self.predicted_max, 4),
            "slo_threshold": self.slo_threshold,
            "will_breach_slo": self.will_breach_slo,
            "minutes_to_breach": (
                round(self.minutes_to_breach, 1)
                if self.minutes_to_breach is not None else None
            ),
            "trend_direction": self.trend_direction,
            "seasonality_detected": self.seasonality_detected,
            "forecast": self.forecasted_values[:10],  # First 10 for API response
            "trained_at": self.trained_at,
        }


# ── Prometheus data fetching ────────────────────────────────────────────────

class PrometheusDataFetcher:
    """
    Fetches time-series data from Prometheus for model training.

    Prometheus stores metrics as time-series: (timestamp, value) pairs.
    We use its /api/v1/query_range endpoint to pull historical windows.
    """

    def __init__(
        self,
        prometheus_url: str = "http://localhost:9090",
        auth: Optional[tuple] = None,
    ):
        self.url = prometheus_url.rstrip("/")
        self.auth = auth

    async def fetch_range(
        self,
        query: str,
        start: datetime,
        end: datetime,
        step: str = "15s",
    ) -> Dict[str, pd.DataFrame]:
        """
        Run a Prometheus range query and return one DataFrame per job label.

        Returns
        -------
        dict of service_name -> DataFrame with columns [ds, y]
        where ds is datetime and y is the metric value.
        """
        if not HTTPX_AVAILABLE:
            raise ImportError("httpx is required: pip install httpx")

        params = {
            "query": query,
            "start": start.timestamp(),
            "end": end.timestamp(),
            "step": step,
        }

        async with httpx.AsyncClient() as client:
            resp = await client.get(
                f"{self.url}/api/v1/query_range",
                params=params,
                auth=self.auth,
                timeout=30.0,
            )
            resp.raise_for_status()
            data = resp.json()

        results: Dict[str, pd.DataFrame] = {}
        for series in data.get("data", {}).get("result", []):
            service = series.get("metric", {}).get("job", "unknown")
            values = series.get("values", [])
            if not values:
                continue

            timestamps = [datetime.fromtimestamp(float(ts), tz=timezone.utc) for ts, _ in values]
            metric_values = []
            for _, v in values:
                try:
                    metric_values.append(float(v))
                except (ValueError, TypeError):
                    metric_values.append(np.nan)

            df = pd.DataFrame({"ds": timestamps, "y": metric_values})
            df = df.dropna(subset=["y"])
            if len(df) >= 10:
                results[service] = df

        return results


# ── Prophet model wrapper ───────────────────────────────────────────────────

class PrometheusProPhetForecaster:
    """
    Wraps Facebook Prophet for infrastructure metric forecasting.

    Usage pattern:
        forecaster = PrometheusProPhetForecaster()
        df = fetcher.fetch_range(...)  # historical data
        result = forecaster.fit_and_forecast(df, service, metric)
    """

    def __init__(
        self,
        forecast_minutes: int = FORECAST_HORIZON_MINUTES,
        changepoint_prior_scale: float = 0.05,
        seasonality_prior_scale: float = 10.0,
        interval_width: float = 0.95,
    ):
        self.forecast_minutes = forecast_minutes
        self.changepoint_prior_scale = changepoint_prior_scale
        self.seasonality_prior_scale = seasonality_prior_scale
        self.interval_width = interval_width

    def fit_and_forecast(
        self,
        df: pd.DataFrame,
        service: str,
        metric: str,
        slo_threshold: Optional[float] = None,
    ) -> ForecastResult:
        """
        Fit Prophet on historical data and forecast ahead.

        Parameters
        ----------
        df : pd.DataFrame
            Training data with columns [ds (datetime), y (float)].
        service : str
            Service name (for labeling results).
        metric : str
            Metric name (e.g., "cpu_usage").
        slo_threshold : float, optional
            If set, determines whether the forecast will breach this threshold.

        Returns
        -------
        ForecastResult
        """
        if not PROPHET_AVAILABLE:
            raise ImportError(
                "Prophet is required: pip install prophet\n"
                "On some systems: conda install -c conda-forge prophet"
            )

        if len(df) < 10:
            raise ValueError(
                f"Not enough data to train Prophet for {service}/{metric}: "
                f"{len(df)} points (need at least 10)"
            )

        # Prophet requires a timezone-naive 'ds' column
        df_train = df.copy()
        if hasattr(df_train["ds"].dtype, "tz") and df_train["ds"].dtype.tz is not None:
            df_train["ds"] = df_train["ds"].dt.tz_localize(None)

        logger.info(
            "Fitting Prophet for %s/%s with %d training points",
            service, metric, len(df_train)
        )

        # Instantiate Prophet
        # - daily_seasonality=True: captures business-hour patterns
        # - weekly_seasonality=False: we typically only have hours of data
        # - changepoint_prior_scale=0.05: conservative trend changes (avoid overfitting)
        model = Prophet(
            daily_seasonality=True,
            weekly_seasonality=False,
            yearly_seasonality=False,
            changepoint_prior_scale=self.changepoint_prior_scale,
            seasonality_prior_scale=self.seasonality_prior_scale,
            interval_width=self.interval_width,
        )

        model.fit(df_train)

        # Generate future timestamps (15-second intervals for the next N minutes)
        last_ts = df_train["ds"].max()
        future_times = [
            last_ts + timedelta(seconds=15 * i)
            for i in range(1, self.forecast_minutes * 4 + 1)
        ]
        future_df = pd.DataFrame({"ds": future_times})

        forecast = model.predict(future_df)

        # Extract key values
        yhat_values = forecast["yhat"].tolist()
        yhat_lower = forecast["yhat_lower"].tolist()
        yhat_upper = forecast["yhat_upper"].tolist()
        ds_values = forecast["ds"].tolist()

        forecasted_values = [
            {
                "ds": str(ds),
                "yhat": round(float(yhat), 4),
                "yhat_lower": round(float(lower), 4),
                "yhat_upper": round(float(upper), 4),
                "minutes_ahead": round((i + 1) * 15 / 60, 2),
            }
            for i, (ds, yhat, lower, upper) in enumerate(
                zip(ds_values, yhat_values, yhat_lower, yhat_upper)
            )
        ]

        current_value = float(df_train["y"].iloc[-1])
        predicted_max = float(max(yhat_values)) if yhat_values else current_value

        # SLO breach analysis
        will_breach_slo = False
        minutes_to_breach = None
        if slo_threshold is not None:
            for i, (yhat, lower, upper) in enumerate(
                zip(yhat_values, yhat_lower, yhat_upper)
            ):
                if yhat >= slo_threshold:
                    will_breach_slo = True
                    minutes_to_breach = (i + 1) * 15 / 60
                    break

        # Trend direction
        if yhat_values:
            first_half_mean = np.mean(yhat_values[:len(yhat_values) // 2])
            second_half_mean = np.mean(yhat_values[len(yhat_values) // 2:])
            change_pct = (second_half_mean - first_half_mean) / max(abs(first_half_mean), 0.001)
            if change_pct > 0.05:
                trend_direction = "rising"
            elif change_pct < -0.05:
                trend_direction = "falling"
            else:
                trend_direction = "stable"
        else:
            trend_direction = "stable"

        # Check for detectable seasonality
        seasonality_detected = False
        try:
            # If the seasonality component has non-trivial variance, it's detectable
            if "daily" in forecast.columns:
                seasonality_std = forecast["daily"].std()
                seasonality_detected = seasonality_std > 0.01 * df_train["y"].std()
        except Exception:
            pass

        return ForecastResult(
            service=service,
            metric=metric,
            forecast_horizon_minutes=self.forecast_minutes,
            training_points=len(df_train),
            forecasted_values=forecasted_values,
            current_value=current_value,
            predicted_max=predicted_max,
            slo_threshold=slo_threshold,
            will_breach_slo=will_breach_slo,
            minutes_to_breach=minutes_to_breach,
            trend_direction=trend_direction,
            seasonality_detected=seasonality_detected,
            model_params={
                "changepoint_prior_scale": self.changepoint_prior_scale,
                "seasonality_prior_scale": self.seasonality_prior_scale,
                "interval_width": self.interval_width,
            },
            trained_at=datetime.now(timezone.utc).isoformat(),
        )


# ── Synthetic data for offline training/testing ─────────────────────────────

def generate_synthetic_metrics(
    service: str = "payment-service",
    metric: str = "cpu_usage",
    hours: float = 6.0,
    inject_spike: bool = False,
) -> pd.DataFrame:
    """
    Generate realistic synthetic Prometheus-style time-series data.

    Used when Prometheus is unavailable (offline training, CI testing).

    The synthetic data includes:
    - A realistic baseline (service-appropriate CPU/latency values)
    - Gaussian noise (natural variation)
    - A daily sinusoidal pattern (business hours load)
    - An optional spike (simulating an incident)
    """
    rng = np.random.default_rng(42)

    # 15-second intervals over `hours` hours
    n_points = int(hours * 3600 / 15)
    start = datetime.now(timezone.utc) - timedelta(hours=hours)
    timestamps = [start + timedelta(seconds=15 * i) for i in range(n_points)]

    # Baselines per service and metric
    baselines = {
        "cpu_usage": {
            "gateway": 20.0, "payment-service": 35.0, "auth-service": 15.0,
            "inventory-service": 20.0, "recommendation-service": 45.0,
            "redis": 10.0, "postgres": 25.0,
        },
        "latency_p95": {
            "gateway": 100.0, "payment-service": 250.0, "auth-service": 50.0,
            "inventory-service": 80.0, "recommendation-service": 300.0,
            "redis": 5.0, "postgres": 20.0,
        },
        "error_rate": {
            "gateway": 0.1, "payment-service": 0.2, "auth-service": 0.05,
            "inventory-service": 0.1, "recommendation-service": 0.15,
            "redis": 0.01, "postgres": 0.02,
        },
    }

    baseline = baselines.get(metric, {}).get(service, 20.0)
    noise_std = baseline * 0.1

    # Sinusoidal daily pattern (peaks at business hours ~9h and 14h)
    hour_of_day = np.array([(start + timedelta(seconds=15 * i)).hour for i in range(n_points)])
    # Peak at hour 14 (2 PM), trough at 4 AM
    seasonality = baseline * 0.15 * np.sin(2 * np.pi * (hour_of_day - 4) / 24)

    values = baseline + seasonality + rng.normal(0, noise_std, n_points)

    if inject_spike:
        # Inject a spike at 75% through the data
        spike_start = int(n_points * 0.75)
        spike_duration = int(n_points * 0.08)
        spike_magnitude = baseline * 2.5
        for i in range(spike_start, min(spike_start + spike_duration, n_points)):
            decay = 1.0 - (i - spike_start) / spike_duration
            values[i] += spike_magnitude * decay

    values = np.clip(values, 0, None)

    df = pd.DataFrame({
        "ds": timestamps,
        "y": values.tolist(),
    })

    return df


# ── Multi-service batch forecasting ────────────────────────────────────────

def run_offline_forecast(
    services: Optional[List[str]] = None,
    metrics: Optional[List[str]] = None,
    hours_history: float = 6.0,
    forecast_minutes: int = FORECAST_HORIZON_MINUTES,
) -> Dict[str, Any]:
    """
    Run batch offline forecasting using synthetic data.

    This is the main entry point for Step 3.9 when you don't have
    a live Prometheus instance.  It demonstrates the full pipeline:
    1. Generate synthetic historical data (or fetch from Prometheus)
    2. Fit Prophet on each (service, metric) pair
    3. Forecast 15 minutes ahead
    4. Check for SLO violations

    Returns
    -------
    dict
        {service: {metric: ForecastResult.to_dict()}}
    """
    if services is None:
        services = ["payment-service", "gateway", "redis", "postgres", "auth-service"]
    if metrics is None:
        metrics = ["cpu_usage", "latency_p95"]

    forecaster = PrometheusProPhetForecaster(forecast_minutes=forecast_minutes)
    results: Dict[str, Any] = {}

    for service in services:
        results[service] = {}
        for metric in metrics:
            logger.info("Forecasting %s / %s ...", service, metric)
            try:
                df = generate_synthetic_metrics(
                    service=service,
                    metric=metric,
                    hours=hours_history,
                    inject_spike=(service == "payment-service" and metric == "cpu_usage"),
                )
                slo_threshold = SLO_THRESHOLDS.get(metric)
                result = forecaster.fit_and_forecast(df, service, metric, slo_threshold)
                results[service][metric] = result.to_dict()
                logger.info(
                    "  %s/%s: current=%.2f, max_predicted=%.2f, "
                    "trend=%s, slo_breach=%s",
                    service, metric,
                    result.current_value, result.predicted_max,
                    result.trend_direction, result.will_breach_slo,
                )
            except Exception as e:
                logger.error("  Failed for %s/%s: %s", service, metric, e)
                results[service][metric] = {"error": str(e)}

    return results


# ── Main ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)s  %(name)s — %(message)s",
    )

    print("\n" + "=" * 70)
    print("Step 3.9 — Prophet Forecasting for Infrastructure Metrics")
    print("=" * 70)

    if not PROPHET_AVAILABLE:
        print("\n⚠️  Prophet is not installed.")
        print("    Install with: pip install prophet")
        print("    Or: conda install -c conda-forge prophet")
        print("\n    Running in DEMO mode — showing data generation only.")
        df = generate_synthetic_metrics("payment-service", "cpu_usage", inject_spike=True)
        print(f"\n📊 Synthetic data shape: {df.shape}")
        print(df.tail())
        raise SystemExit(0)

    print("\n🚀 Running offline batch forecast (6 services × 2 metrics)...")
    results = run_offline_forecast(
        services=["payment-service", "gateway", "redis", "postgres"],
        metrics=["cpu_usage", "latency_p95"],
        hours_history=6.0,
        forecast_minutes=15,
    )

    print("\n" + "=" * 70)
    print("FORECAST RESULTS SUMMARY")
    print("=" * 70)

    slo_breach_warnings = []

    for service, metric_results in results.items():
        for metric, result in metric_results.items():
            if "error" in result:
                print(f"  ❌ {service}/{metric}: {result['error']}")
                continue

            status_emoji = "🔴" if result["will_breach_slo"] else "🟢"
            trend_emoji = {"rising": "📈", "falling": "📉", "stable": "➡️"}.get(
                result["trend_direction"], "➡️"
            )

            print(
                f"  {status_emoji} {service:30s} {metric:15s}  "
                f"current={result['current_value']:7.2f}  "
                f"max_pred={result['predicted_max']:7.2f}  "
                f"{trend_emoji} {result['trend_direction']:8s}  "
                f"pts={result['training_points']}"
            )

            if result["will_breach_slo"]:
                slo_breach_warnings.append(
                    f"    ⚠️  {service}/{metric} will breach SLO "
                    f"({result['slo_threshold']}) in "
                    f"{result['minutes_to_breach']:.1f} minutes"
                )

    if slo_breach_warnings:
        print("\n⚠️  SLO BREACH PREDICTIONS:")
        for w in slo_breach_warnings:
            print(w)

    print("\n" + "=" * 70)
    print("✅ Step 3.9 complete — Prophet forecasting pipeline works!")
    print("=" * 70)
    print("\nWhat you learned:")
    print("  1. Prophet decomposes time-series into trend + seasonality + noise")
    print("  2. It handles missing data and outliers gracefully")
    print("  3. The changepoint_prior_scale controls how 'flexible' the trend is")
    print("  4. SLO breach prediction = check if yhat crosses threshold")
    print("\nNext: Step 3.10 — XGBoost regression for time-series forecasting")
