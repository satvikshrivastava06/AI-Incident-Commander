"""
Forecasting Engine — Step 3.12 (Milestone 3.D)
================================================
Serves the best-performing forecasting model via FastAPI.

Endpoints:
  GET  /health                        — liveness check
  POST /forecast                      — forecast for a service+metric
  GET  /forecast/{service}/{metric}   — GET version of forecast
  POST /forecast/batch                — forecast multiple services
  GET  /models/compare                — compare all three models

Learning Objective:
  Model comparison → productionization decisions; serving a model
  inside a FastAPI service with graceful fallback between models.

Architecture:
  The forecasting engine sits alongside the other backend services.
  It is called by the dashboard when users want to see "what happens
  to this metric in the next 15 minutes?"

  Request flow:
    Dashboard → GET /forecast/payment-service/cpu_usage
             ← {prophet_result, xgboost_result, tft_result, consensus}
"""

from __future__ import annotations

import logging
import os
import sys
from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# Add ml/forecasting to path so we can import our forecast modules
_project_root = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_project_root / "ml" / "forecasting"))

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("forecasting-engine")


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not set. "
            f"Copy .env.example to .env and fill in a real value."
        )
    return value


API_KEY = require_env("API_KEY")

# ── Import forecasting modules ─────────────────────────────────────────────

try:
    from prophet_forecast import (
        PrometheusProPhetForecaster,
        generate_synthetic_metrics,
        SLO_THRESHOLDS,
        PROPHET_AVAILABLE,
    )
    PROPHET_MODULE_LOADED = True
except ImportError as e:
    logger.warning("Could not load prophet_forecast: %s", e)
    PROPHET_MODULE_LOADED = False
    PROPHET_AVAILABLE = False
    SLO_THRESHOLDS = {"cpu_usage": 80.0, "latency_p95": 500.0, "error_rate": 1.0}

try:
    from xgboost_forecast import fit_and_forecast as xgb_fit_and_forecast, XGBOOST_AVAILABLE
    XGB_MODULE_LOADED = True
except ImportError as e:
    logger.warning("Could not load xgboost_forecast: %s", e)
    XGB_MODULE_LOADED = False
    XGBOOST_AVAILABLE = False

try:
    from tft_forecast import fit_and_forecast_tft, TORCH_AVAILABLE, PF_AVAILABLE
    TFT_MODULE_LOADED = True
except ImportError as e:
    logger.warning("Could not load tft_forecast: %s", e)
    TFT_MODULE_LOADED = False
    TORCH_AVAILABLE = False

# ── FastAPI App ────────────────────────────────────────────────────────────

app = FastAPI(
    title="Forecasting Engine",
    description=(
        "Serves 15-minute-ahead infrastructure metric forecasts using "
        "Prophet, XGBoost, and Temporal Fusion Transformer models. "
        "Part of the AI Incident Commander platform."
    ),
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Authentication ─────────────────────────────────────────────────────────

async def verify_api_key(x_api_key: str = Header(...)) -> None:
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


# ── Pydantic Models ────────────────────────────────────────────────────────

class ForecastRequest(BaseModel):
    service: str = Field(..., description="Service name, e.g. 'payment-service'")
    metric: str = Field(
        ...,
        description="Metric name: 'cpu_usage', 'latency_p95', or 'error_rate'"
    )
    models: List[str] = Field(
        default=["prophet", "xgboost", "tft"],
        description="Which models to run. All three by default."
    )
    horizon_minutes: int = Field(
        default=15,
        ge=1,
        le=60,
        description="Forecast horizon in minutes (1–60)",
    )
    inject_spike: bool = Field(
        default=False,
        description=(
            "For testing: inject an artificial spike into the synthetic data "
            "to verify SLO breach detection."
        )
    )


class BatchForecastRequest(BaseModel):
    services: List[str] = Field(
        default=["payment-service", "gateway", "redis", "auth-service"],
        description="Services to forecast",
    )
    metric: str = Field(
        default="cpu_usage",
        description="Single metric to forecast across all services",
    )
    models: List[str] = Field(default=["prophet", "xgboost"])
    horizon_minutes: int = Field(default=15, ge=1, le=60)


# ── Core forecasting logic ─────────────────────────────────────────────────

KNOWN_SERVICES = [
    "gateway", "auth-service", "payment-service",
    "inventory-service", "recommendation-service",
    "notification-service", "redis", "postgres",
]

KNOWN_METRICS = ["cpu_usage", "latency_p95", "error_rate"]


def run_prophet_forecast(
    service: str,
    metric: str,
    horizon_minutes: int,
    inject_spike: bool,
) -> Dict[str, Any]:
    """
    Run Prophet forecast and return serializable result.
    """
    if not PROPHET_MODULE_LOADED or not PROPHET_AVAILABLE:
        return {
            "error": "Prophet not available. Install with: pip install prophet",
            "available": False,
        }

    try:
        df = generate_synthetic_metrics(
            service=service,
            metric=metric,
            hours=6.0,
            inject_spike=inject_spike,
        )
        forecaster = PrometheusProPhetForecaster(forecast_minutes=horizon_minutes)
        result = forecaster.fit_and_forecast(
            df, service, metric,
            slo_threshold=SLO_THRESHOLDS.get(metric),
        )
        return {"available": True, **result.to_dict()}
    except Exception as e:
        logger.error("Prophet forecast failed for %s/%s: %s", service, metric, e)
        return {"error": str(e), "available": False}


def run_xgboost_forecast(
    service: str,
    metric: str,
    horizon_minutes: int,
    inject_spike: bool,
) -> Dict[str, Any]:
    """
    Run XGBoost regression forecast.
    """
    if not XGB_MODULE_LOADED or not XGBOOST_AVAILABLE:
        return {
            "error": "XGBoost not available. Install with: pip install xgboost",
            "available": False,
        }

    try:
        # Import here to avoid circular dependency issues at module level
        if PROPHET_MODULE_LOADED:
            df = generate_synthetic_metrics(
                service=service, metric=metric, hours=6.0, inject_spike=inject_spike
            )
        else:
            raise ImportError("generate_synthetic_metrics not available")

        n_steps = horizon_minutes * 4  # 4 × 15s per minute
        result = xgb_fit_and_forecast(
            df, service, metric,
            n_steps=n_steps,
            slo_threshold=SLO_THRESHOLDS.get(metric),
        )
        return {"available": True, **result.to_dict()}
    except Exception as e:
        logger.error("XGBoost forecast failed for %s/%s: %s", service, metric, e)
        return {"error": str(e), "available": False}


def run_tft_forecast(
    service: str,
    metric: str,
    horizon_minutes: int,
    inject_spike: bool,
) -> Dict[str, Any]:
    """
    Run TFT-style attention forecast.
    """
    if not TFT_MODULE_LOADED:
        return {
            "error": "TFT module not loaded.",
            "available": False,
        }

    try:
        if PROPHET_MODULE_LOADED:
            df = generate_synthetic_metrics(
                service=service, metric=metric, hours=6.0, inject_spike=inject_spike
            )
        else:
            raise ImportError("generate_synthetic_metrics not available")

        n_steps = horizon_minutes * 4
        result = fit_and_forecast_tft(
            df, service, metric,
            n_steps=n_steps,
            slo_threshold=SLO_THRESHOLDS.get(metric),
            use_full_tft=PF_AVAILABLE and TORCH_AVAILABLE,
        )
        return {"available": True, **result.to_dict()}
    except Exception as e:
        logger.error("TFT forecast failed for %s/%s: %s", service, metric, e)
        return {"error": str(e), "available": False}


def compute_consensus(
    prophet_result: Dict[str, Any],
    xgb_result: Dict[str, Any],
    tft_result: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Compute a consensus forecast from all three models.

    Strategy:
    - Average the predicted_max values from available models
    - SLO breach is True if ANY model predicts a breach (conservative)
    - Trend: majority vote

    This is "model ensembling" at its simplest.  A weighted ensemble
    (weighting by recent validation accuracy) would be more principled.
    """
    available_results = []
    for r in [prophet_result, xgb_result, tft_result]:
        if r.get("available") and "predicted_max" in r:
            available_results.append(r)

    if not available_results:
        return {"error": "No models produced a valid forecast"}

    avg_max = float(sum(r["predicted_max"] for r in available_results) / len(available_results))
    any_slo_breach = any(r.get("will_breach_slo", False) for r in available_results)

    trend_votes: Dict[str, int] = {}
    for r in available_results:
        t = r.get("trend_direction", "stable")
        trend_votes[t] = trend_votes.get(t, 0) + 1
    consensus_trend = max(trend_votes, key=lambda k: trend_votes[k])

    return {
        "models_used": len(available_results),
        "consensus_predicted_max": round(avg_max, 4),
        "will_breach_slo": any_slo_breach,
        "consensus_trend": consensus_trend,
        "confidence": "high" if len(available_results) == 3 else "medium",
    }


# ── Routes ─────────────────────────────────────────────────────────────────

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "forecasting-engine",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "models_available": {
            "prophet": PROPHET_AVAILABLE and PROPHET_MODULE_LOADED,
            "xgboost": XGBOOST_AVAILABLE and XGB_MODULE_LOADED,
            "tft": TFT_MODULE_LOADED,
            "pytorch": TORCH_AVAILABLE,
            "pytorch_forecasting": PF_AVAILABLE if TFT_MODULE_LOADED else False,
        },
    }


@app.post("/forecast", dependencies=[Depends(verify_api_key)])
def forecast_service(request: ForecastRequest) -> Dict[str, Any]:
    """
    Forecast a single service's metric using one or more models.

    Returns side-by-side results from all requested models plus a consensus.
    """
    service = request.service
    metric = request.metric

    if service not in KNOWN_SERVICES:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown service: {service}. Known services: {KNOWN_SERVICES}"
        )
    if metric not in KNOWN_METRICS:
        raise HTTPException(
            status_code=400,
            detail=f"Unknown metric: {metric}. Known metrics: {KNOWN_METRICS}"
        )

    logger.info(
        "Forecasting %s/%s — horizon=%dmin, models=%s",
        service, metric, request.horizon_minutes, request.models
    )

    results: Dict[str, Any] = {
        "service": service,
        "metric": metric,
        "horizon_minutes": request.horizon_minutes,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    prophet_r = {}
    xgb_r = {}
    tft_r = {}

    if "prophet" in request.models:
        prophet_r = run_prophet_forecast(
            service, metric, request.horizon_minutes, request.inject_spike
        )
        results["prophet"] = prophet_r

    if "xgboost" in request.models:
        xgb_r = run_xgboost_forecast(
            service, metric, request.horizon_minutes, request.inject_spike
        )
        results["xgboost"] = xgb_r

    if "tft" in request.models:
        tft_r = run_tft_forecast(
            service, metric, request.horizon_minutes, request.inject_spike
        )
        results["tft"] = tft_r

    results["consensus"] = compute_consensus(prophet_r, xgb_r, tft_r)
    return results


@app.get("/forecast/{service}/{metric}", dependencies=[Depends(verify_api_key)])
def forecast_service_get(
    service: str,
    metric: str,
    horizon_minutes: int = Query(default=15, ge=1, le=60),
    models: str = Query(default="prophet,xgboost", description="Comma-separated model list"),
) -> Dict[str, Any]:
    """
    GET version of /forecast for dashboard use.
    """
    model_list = [m.strip() for m in models.split(",") if m.strip()]
    request = ForecastRequest(
        service=service,
        metric=metric,
        models=model_list,
        horizon_minutes=horizon_minutes,
    )
    return forecast_service(request)


@app.post("/forecast/batch", dependencies=[Depends(verify_api_key)])
def forecast_batch(request: BatchForecastRequest) -> Dict[str, Any]:
    """
    Forecast a single metric across multiple services simultaneously.

    Useful for generating a heat map of "which services are most at risk
    of SLO violation in the next 15 minutes?"
    """
    results = {}
    slo_alerts = []

    for service in request.services:
        service_results: Dict[str, Any] = {}

        if "prophet" in request.models:
            pr = run_prophet_forecast(
                service, request.metric, request.horizon_minutes, inject_spike=False
            )
            service_results["prophet"] = pr
            if pr.get("will_breach_slo"):
                slo_alerts.append({
                    "service": service,
                    "metric": request.metric,
                    "model": "prophet",
                    "minutes_to_breach": pr.get("minutes_to_breach"),
                })

        if "xgboost" in request.models:
            xr = run_xgboost_forecast(
                service, request.metric, request.horizon_minutes, inject_spike=False
            )
            service_results["xgboost"] = xr
            if xr.get("will_breach_slo"):
                slo_alerts.append({
                    "service": service,
                    "metric": request.metric,
                    "model": "xgboost",
                    "minutes_to_breach": xr.get("minutes_to_breach"),
                })

        results[service] = service_results

    return {
        "metric": request.metric,
        "horizon_minutes": request.horizon_minutes,
        "services": results,
        "slo_alerts": slo_alerts,
        "alert_count": len(slo_alerts),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/models/compare", dependencies=[Depends(verify_api_key)])
def compare_models(
    service: str = Query(default="payment-service"),
    metric: str = Query(default="cpu_usage"),
) -> Dict[str, Any]:
    """
    Run all three models side-by-side and return a comparison table.

    This is the "best-performing model" selection endpoint referenced
    in the roadmap (Step 3.12: "Serve the best-performing model via FastAPI").
    """
    horizon = 15
    inject_spike = service == "payment-service"

    prophet_r = run_prophet_forecast(service, metric, horizon, inject_spike)
    xgb_r = run_xgboost_forecast(service, metric, horizon, inject_spike)
    tft_r = run_tft_forecast(service, metric, horizon, inject_spike)

    # Build comparison table
    comparison = []
    for model_name, r in [("prophet", prophet_r), ("xgboost", xgb_r), ("tft", tft_r)]:
        if r.get("available") and "predicted_max" in r:
            comparison.append({
                "model": model_name,
                "predicted_max": r.get("predicted_max"),
                "trend": r.get("trend_direction"),
                "will_breach_slo": r.get("will_breach_slo"),
                "minutes_to_breach": r.get("minutes_to_breach"),
                "training_points": r.get("training_points"),
                "mae": r.get("evaluation", {}).get("mae"),  # XGBoost only
                "available": True,
            })
        else:
            comparison.append({
                "model": model_name,
                "available": False,
                "error": r.get("error", "unknown"),
            })

    # Pick best model heuristic: prefer XGBoost (has explicit MAE metric),
    # fall back to Prophet, then TFT
    best_model = "xgboost"
    for entry in comparison:
        if entry["available"] and entry["model"] == "xgboost":
            best_model = "xgboost"
            break
    else:
        for entry in comparison:
            if entry["available"]:
                best_model = entry["model"]
                break

    return {
        "service": service,
        "metric": metric,
        "comparison": comparison,
        "recommended_model": best_model,
        "recommendation_reason": (
            "XGBoost preferred for short-horizon tabular forecasting; "
            "Prophet for longer horizons with strong seasonality; "
            "TFT for multi-variate multi-horizon at scale."
        ),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ── Entrypoint ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8010)
