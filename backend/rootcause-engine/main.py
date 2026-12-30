"""
ML Model Serving for Root Cause Engine — Step 3.5
==================================================
Adds ML-based root cause prediction alongside the existing rule-based endpoint.

New Endpoints:
  POST /rootcause/{incident_id}     → Rule-based (existing)
  POST /rootcause/{incident_id}/ml  → ML-based (new)
  GET  /models/status               → Check which models are loaded

This demonstrates versioning strategies: serving both rule-based and ML-based
predictions side-by-side, allowing gradual migration and A/B testing.

Learning Objective:
  Serving a model inside an existing API; versioning strategies side by side.
"""

import logging
import os
import json
import pickle
from datetime import datetime, timedelta
from pathlib import Path
from statistics import mean, stdev
from typing import Optional, Dict, Any, List

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
import numpy as np

from rules import rank_probable_causes
from gnn_model import predict_gnn_root_cause, gnn_loader

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("rootcause-engine")


def require_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise RuntimeError(
            f"Required environment variable '{name}' is not set. "
            f"Copy .env.example to .env in this directory and fill in a real value."
        )
    return value


API_KEY = require_env("API_KEY")
OUTGOING_HEADERS = {"X-API-Key": API_KEY}

PROMETHEUS_USER = os.getenv("PROMETHEUS_USER", "admin")
PROMETHEUS_PASSWORD = require_env("PROMETHEUS_PASSWORD")
PROMETHEUS_AUTH = (PROMETHEUS_USER, PROMETHEUS_PASSWORD)

INCIDENT_ENGINE_URL = os.getenv("INCIDENT_ENGINE_URL", "http://localhost:8007")
DEPENDENCY_GRAPH_URL = os.getenv("DEPENDENCY_GRAPH_URL", "http://localhost:8006")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")

app = FastAPI(
    title="Root Cause Engine",
    description="Rule-based and ML-based root-cause ranking for incidents.",
    version="0.8.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5174"],
    allow_methods=["*"],
    allow_headers=["*"],
)


async def verify_api_key(x_api_key: str = Header(...)) -> None:
    if x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Invalid or missing API key")


LATENCY_QUERY = (
    'sum(rate(http_request_duration_seconds_sum[1m])) by (job) '
    '/ '
    'sum(rate(http_request_duration_seconds_count[1m])) by (job)'
)

BASELINE_WINDOW_MINUTES = 15
BASELINE_STEP_SECONDS = 15
MIN_BASELINE_SAMPLES = 5


# ── ML Model Loading ───────────────────────────────────────────────────────

class MLModelLoader:
    """
    Loads and caches XGBoost/LightGBM models for root cause prediction.
    """
    def __init__(self):
        self.xgboost_model = None
        self.lightgbm_model = None
        self.feature_names = None
        self.model_metadata = {}
        self.load_models()

    def load_models(self):
        """
        Load both XGBoost and LightGBM models from artifacts directory.
        """
        artifacts_dir = Path(__file__).parent.parent.parent / "ml" / "rca-models" / "artifacts"

        # Try loading XGBoost
        xgb_path = artifacts_dir / "xgboost_model_latest.pkl"
        if xgb_path.exists():
            try:
                with open(xgb_path, 'rb') as f:
                    self.xgboost_model = pickle.load(f)
                logger.info(f"✅ Loaded XGBoost model from {xgb_path}")
                self.model_metadata["xgboost"] = {"loaded": True, "path": str(xgb_path)}
            except Exception as e:
                logger.error(f"❌ Failed to load XGBoost model: {e}")
                self.model_metadata["xgboost"] = {"loaded": False, "error": str(e)}
        else:
            logger.warning(f"⚠️  XGBoost model not found at {xgb_path}")
            self.model_metadata["xgboost"] = {"loaded": False, "error": "Model file not found"}

        # Try loading LightGBM
        lgb_path = artifacts_dir / "lightgbm_model_latest.pkl"
        if lgb_path.exists():
            try:
                with open(lgb_path, 'rb') as f:
                    self.lightgbm_model = pickle.load(f)
                logger.info(f"✅ Loaded LightGBM model from {lgb_path}")
                self.model_metadata["lightgbm"] = {"loaded": True, "path": str(lgb_path)}
            except Exception as e:
                logger.error(f"❌ Failed to load LightGBM model: {e}")
                self.model_metadata["lightgbm"] = {"loaded": False, "error": str(e)}
        else:
            logger.warning(f"⚠️  LightGBM model not found at {lgb_path}")
            self.model_metadata["lightgbm"] = {"loaded": False, "error": "Model file not found"}

        # Load feature names
        features_path = artifacts_dir / "feature_names_latest.json"
        if features_path.exists():
            try:
                with open(features_path, 'r') as f:
                    self.feature_names = json.load(f)
                logger.info(f"✅ Loaded feature names: {self.feature_names}")
            except Exception as e:
                logger.error(f"❌ Failed to load feature names: {e}")
        else:
            logger.warning(f"⚠️  Feature names not found at {features_path}")

    def get_model(self, model_type: str = "xgboost"):
        """
        Get a loaded model by type.
        """
        if model_type == "xgboost":
            return self.xgboost_model
        elif model_type == "lightgbm":
            return self.lightgbm_model
        else:
            raise ValueError(f"Unknown model type: {model_type}")

    def is_available(self, model_type: str = "xgboost") -> bool:
        """
        Check if a model is loaded and ready.
        """
        return self.get_model(model_type) is not None


# Global model loader instance
ml_loader = MLModelLoader()


# ── Feature Extraction for ML Inference ────────────────────────────────────

async def extract_features_for_service(
    service_name: str,
    affected_service: str,
    graph: Dict[str, Any],
    latency_zscores: Dict[str, float],
    incident_timestamp: datetime,
    client: httpx.AsyncClient
) -> Dict[str, float]:
    """
    Extract feature vector for ML model inference.

    Features (must match training):
    - cpu_usage_delta
    - mem_usage_delta
    - latency_p95_delta
    - error_rate_delta
    - dependency_distance
    - centrality
    - in_degree
    - out_degree
    - time_since_deployment
    - deployment_in_window
    """
    features = {}

    # 1. Telemetry features (simplified - use z-scores as proxies)
    features["cpu_usage_delta"] = 0.0  # TODO: Query from Prometheus
    features["mem_usage_delta"] = 0.0  # TODO: Query from Prometheus
    features["latency_p95_delta"] = latency_zscores.get(service_name, 0.0)
    features["error_rate_delta"] = 0.0  # TODO: Query from Prometheus

    # 2. Graph features
    # Dependency distance from affected service
    distance = compute_graph_distance(service_name, affected_service, graph)
    features["dependency_distance"] = float(distance)

    # Centrality (simplified - use degree as proxy)
    in_deg = len([e for e in graph["edges"] if e["target"] == service_name])
    out_deg = len([e for e in graph["edges"] if e["source"] == service_name])
    features["centrality"] = (in_deg + out_deg) / max(len(graph["nodes"]), 1)
    features["in_degree"] = float(in_deg)
    features["out_degree"] = float(out_deg)

    # 3. Deployment features
    try:
        deploy_resp = await client.get(
            f"{INCIDENT_ENGINE_URL}/deployments/latest",
            params={"service_name": service_name},
            headers=OUTGOING_HEADERS,
            timeout=5.0
        )
        if deploy_resp.status_code == 200:
            deployment = deploy_resp.json()
            deployed_at = datetime.fromisoformat(deployment["deployed_at"].replace('Z', '+00:00'))
            time_delta = (incident_timestamp - deployed_at).total_seconds()
            features["time_since_deployment"] = time_delta
            features["deployment_in_window"] = 1.0 if time_delta <= 3600 else 0.0
        else:
            features["time_since_deployment"] = float('inf')
            features["deployment_in_window"] = 0.0
    except Exception as e:
        logger.warning(f"Could not fetch deployment info for {service_name}: {e}")
        features["time_since_deployment"] = float('inf')
        features["deployment_in_window"] = 0.0

    return features


def compute_graph_distance(source: str, target: str, graph: Dict[str, Any]) -> int:
    """
    Compute shortest path distance from source to target in dependency graph.
    Returns 0 if source == target, inf if not reachable.
    """
    if source == target:
        return 0

    # BFS to find shortest path
    from collections import deque

    # Build adjacency list (bidirectional for simplicity)
    adj = {}
    for edge in graph["edges"]:
        src, tgt = edge["source"], edge["target"]
        adj.setdefault(src, []).append(tgt)
        adj.setdefault(tgt, []).append(src)

    visited = {source}
    queue = deque([(source, 0)])

    while queue:
        current, dist = queue.popleft()
        if current == target:
            return dist

        for neighbor in adj.get(current, []):
            if neighbor not in visited:
                visited.add(neighbor)
                queue.append((neighbor, dist + 1))

    return 999  # Not reachable


async def predict_root_cause_ml(
    incident_id: str,
    model_type: str = "xgboost"
) -> Dict[str, Any]:
    """
    ML-based root cause prediction.

    1. Fetch incident details
    2. Get candidate services (from graph)
    3. Extract features for each candidate
    4. Run ML model to get probabilities
    5. Rank by probability
    """
    if not ml_loader.is_available(model_type):
        raise HTTPException(
            status_code=503,
            detail=f"{model_type.upper()} model not loaded. Train and save the model first."
        )

    model = ml_loader.get_model(model_type)
    feature_names = ml_loader.feature_names

    if not feature_names:
        raise HTTPException(
            status_code=503,
            detail="Feature names not loaded. Cannot perform inference."
        )

    async with httpx.AsyncClient() as client:
        # 1. Fetch incident
        incident_resp = await client.get(
            f"{INCIDENT_ENGINE_URL}/incidents/{incident_id}",
            headers=OUTGOING_HEADERS,
            timeout=10.0
        )
        if incident_resp.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
        incident_resp.raise_for_status()
        incident = incident_resp.json()

        affected_service = incident["service_name"]
        incident_timestamp = datetime.fromisoformat(incident["detected_at"].replace('Z', '+00:00'))

        # 2. Fetch dependency graph
        graph_resp = await client.get(
            f"{DEPENDENCY_GRAPH_URL}/graph",
            headers=OUTGOING_HEADERS,
            timeout=10.0
        )
        graph_resp.raise_for_status()
        graph = graph_resp.json()

        # 3. Get latency z-scores
        latency_zscores = await compute_latency_zscores(client)

        # 4. Candidate services (all services in graph)
        candidate_services = [node["id"] for node in graph["nodes"]]

        # 5. Extract features for each candidate
        predictions = []
        for service in candidate_services:
            try:
                features = await extract_features_for_service(
                    service,
                    affected_service,
                    graph,
                    latency_zscores,
                    incident_timestamp,
                    client
                )

                # Build feature vector in correct order
                feature_vector = [features[fname] for fname in feature_names]

                # Handle inf values (replace with large number)
                feature_vector = [
                    min(val, 1e6) if val != float('-inf') else -1e6
                    for val in feature_vector
                ]

                # Predict probability
                X = np.array(feature_vector).reshape(1, -1)
                probability = model.predict_proba(X)[0, 1]  # Probability of being root cause

                predictions.append({
                    "service": service,
                    "probability": float(probability),
                    "confidence": "high" if probability > 0.7 else "medium" if probability > 0.4 else "low",
                })
            except Exception as e:
                logger.error(f"Error extracting features for {service}: {e}")
                continue

        # 6. Sort by probability descending
        predictions.sort(key=lambda x: x["probability"], reverse=True)

        # 7. Format as ranked causes (top 5)
        ranked_causes = [
            {
                "service": p["service"],
                "probability": p["probability"],
                "confidence": p["confidence"],
                "reason": f"ML model ({model_type}) prediction"
            }
            for p in predictions[:5]
        ]

        return {
            "incident_id": incident_id,
            "affected_service": affected_service,
            "probable_causes": ranked_causes,
            "model_type": model_type,
            "timestamp": datetime.utcnow().isoformat(),
        }


async def compute_latency_zscores(client: httpx.AsyncClient) -> dict[str, float]:
    now = datetime.utcnow()
    baseline_start = now - timedelta(minutes=BASELINE_WINDOW_MINUTES)

    try:
        range_resp = await client.get(
            f"{PROMETHEUS_URL}/api/v1/query_range",
            params={
                "query": LATENCY_QUERY,
                "start": baseline_start.timestamp(),
                "end": now.timestamp(),
                "step": f"{BASELINE_STEP_SECONDS}s",
            },
            auth=PROMETHEUS_AUTH,
            timeout=15.0,
        )
        range_resp.raise_for_status()
        range_data = range_resp.json()
    except httpx.HTTPError as exc:
        logger.warning("Could not fetch latency history from Prometheus: %s", exc)
        return {}

    zscores: dict[str, float] = {}
    for series in range_data.get("data", {}).get("result", []):
        service = series["metric"].get("job")
        if service is None:
            continue

        values = []
        for _, value_str in series.get("values", []):
            try:
                values.append(float(value_str))
            except ValueError:
                continue

        if len(values) < MIN_BASELINE_SAMPLES:
            continue

        *baseline_values, current_value = values
        if len(baseline_values) < 2:
            continue

        baseline_mean = mean(baseline_values)
        baseline_stdev = stdev(baseline_values)

        if baseline_stdev == 0:
            zscores[service] = 0.0 if current_value == baseline_mean else 10.0
            continue

        zscores[service] = (current_value - baseline_mean) / baseline_stdev

    return zscores


# ── Routes ─────────────────────────────────────────────────────────────────

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "rootcause-engine",
        "timestamp": datetime.utcnow().isoformat(),
        "ml_models": {
            "xgboost": ml_loader.is_available("xgboost"),
            "lightgbm": ml_loader.is_available("lightgbm"),
        }
    }


@app.get("/models/status", dependencies=[Depends(verify_api_key)])
def get_models_status():
    """
    Check which ML models are loaded and available.
    """
    return {
        "models": ml_loader.model_metadata,
        "feature_names": ml_loader.feature_names,
        "default_model": "xgboost" if ml_loader.is_available("xgboost") else "lightgbm",
    }


@app.post("/rootcause/{incident_id}", dependencies=[Depends(verify_api_key)])
async def get_root_cause(incident_id: str):
    """
    Rule-based root cause analysis (existing endpoint).
    """
    async with httpx.AsyncClient() as client:
        incident_resp = await client.get(
            f"{INCIDENT_ENGINE_URL}/incidents/{incident_id}", headers=OUTGOING_HEADERS, timeout=10.0
        )
        if incident_resp.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
        incident_resp.raise_for_status()
        incident = incident_resp.json()
        affected_service = incident["service_name"]

        graph_resp = await client.get(f"{DEPENDENCY_GRAPH_URL}/graph", headers=OUTGOING_HEADERS, timeout=10.0)
        graph_resp.raise_for_status()
        graph = graph_resp.json()

        predecessors = [e["source"] for e in graph["edges"] if e["target"] == affected_service]
        successors = [e["target"] for e in graph["edges"] if e["source"] == affected_service]

        open_resp = await client.get(
            f"{INCIDENT_ENGINE_URL}/incidents", params={"status": "open"}, headers=OUTGOING_HEADERS, timeout=10.0
        )
        open_resp.raise_for_status()
        open_incident_services = {
            item["service_name"] for item in open_resp.json() if item["id"] != incident_id
        }

        latency_zscores = await compute_latency_zscores(client)

        ranked_causes = rank_probable_causes(
            affected_service=affected_service,
            predecessors=predecessors,
            successors=successors,
            open_incident_services=open_incident_services,
            latency_zscores=latency_zscores,
        )

        try:
            await client.post(
                f"{INCIDENT_ENGINE_URL}/incidents/{incident_id}/predictions",
                json={"ranked_causes": ranked_causes},
                headers=OUTGOING_HEADERS,
                timeout=10.0,
            )
        except httpx.HTTPError as exc:
            logger.warning("Failed to record prediction for incident %s: %s", incident_id, exc)

    return {
        "incident_id": incident_id,
        "affected_service": affected_service,
        "probable_causes": ranked_causes,
        "method": "rule-based",
    }


@app.post("/rootcause/{incident_id}/ml", dependencies=[Depends(verify_api_key)])
async def get_root_cause_ml(incident_id: str, model: str = "xgboost"):
    """
    ML-based root cause analysis (new endpoint).

    Query params:
        model: "xgboost" or "lightgbm" (default: xgboost)
    """
    if model not in ["xgboost", "lightgbm"]:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid model type: {model}. Choose 'xgboost' or 'lightgbm'."
        )

    result = await predict_root_cause_ml(incident_id, model_type=model)
    return result


@app.post("/rootcause/{incident_id}/with-deployment", dependencies=[Depends(verify_api_key)])
async def get_root_cause_with_deployment(incident_id: str):
    """
    Rule-based root cause analysis WITH deployment correlation boost.

    This calls the rule-based endpoint, then sends the result to incident-engine's
    /rootcause-with-deployment endpoint to apply deployment boosts.
    """
    async with httpx.AsyncClient() as client:
        # First get rule-based root cause
        rule_resp = await client.post(
            f"{INCIDENT_ENGINE_URL}/rootcause/{incident_id}",
            headers=OUTGOING_HEADERS,
            timeout=10.0
        )
        if rule_resp.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
        rule_resp.raise_for_status()
        rule_result = rule_resp.json()

        ranked_causes = rule_result.get("probable_causes", [])

        # Now apply deployment correlation via incident-engine
        deploy_resp = await client.post(
            f"{INCIDENT_ENGINE_URL}/incidents/{incident_id}/rootcause-with-deployment",
            json={"ranked_causes": ranked_causes},
            headers=OUTGOING_HEADERS,
            timeout=10.0
        )
        deploy_resp.raise_for_status()
        deploy_result = deploy_resp.json()

    return {
        "incident_id": incident_id,
        "affected_service": rule_result.get("affected_service"),
        "probable_causes": deploy_result.get("boosted_causes", []),
        "method": "rule-based + deployment correlation",
    }


@app.post("/rootcause/{incident_id}/ml-with-deployment", dependencies=[Depends(verify_api_key)])
async def get_root_cause_ml_with_deployment(incident_id: str, model: str = "xgboost"):
    """
    ML-based root cause analysis WITH deployment correlation boost.

    This calls the ML-based endpoint, then sends the result to incident-engine's
    /rootcause-with-deployment endpoint to apply deployment boosts.
    """
    if model not in ["xgboost", "lightgbm"]:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid model type: {model}. Choose 'xgboost' or 'lightgbm'."
        )

    async with httpx.AsyncClient() as client:
        # First get ML-based root cause
        ml_result = await predict_root_cause_ml(incident_id, model_type=model)
        ranked_causes = ml_result.get("probable_causes", [])

        # Now apply deployment correlation via incident-engine
        deploy_resp = await client.post(
            f"{INCIDENT_ENGINE_URL}/incidents/{incident_id}/rootcause-with-deployment",
            json={"ranked_causes": ranked_causes},
            headers=OUTGOING_HEADERS,
            timeout=10.0
        )
        deploy_resp.raise_for_status()
        deploy_result = deploy_resp.json()

    return {
        "incident_id": incident_id,
        "affected_service": ml_result.get("affected_service"),
        "probable_causes": deploy_result.get("boosted_causes", []),
        "method": f"ML ({model}) + deployment correlation",
        "model_type": model,
    }


@app.get("/models/gnn/status", dependencies=[Depends(verify_api_key)])
def get_gnn_models_status():
    """
    Check which GNN models are loaded and available.
    """
    return {
        "models": gnn_loader.list_models(),
        "available": list(gnn_loader.models.keys()),
    }


@app.post("/rootcause/{incident_id}/gnn", dependencies=[Depends(verify_api_key)])
async def get_root_cause_gnn(incident_id: str, model: str = "graphsage"):
    """
    GNN-based root cause analysis.

    Query params:
        model: "graphsage", "gat", or "temporal" (default: graphsage)
    """
    if model not in ["graphsage", "gat", "temporal"]:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid model type: {model}. Choose 'graphsage', 'gat', or 'temporal'."
        )

    if not gnn_loader.is_available(model):
        raise HTTPException(
            status_code=503,
            detail=f"{model.upper()} model not loaded. Available: {list(gnn_loader.models.keys())}"
        )

    result = await predict_gnn_root_cause(incident_id, model_type=model)
    return result


@app.post("/rootcause/{incident_id}/temporal", dependencies=[Depends(verify_api_key)])
async def get_temporal_prediction(incident_id: str):
    """
    Temporal GNN prediction: which service will fail NEXT?

    This is the predictive failure propagation endpoint (Milestone 4.B).
    """
    result = await predict_gnn_root_cause(incident_id, model_type="temporal")
    result["method"] = "temporal-gnn-predictive"
    return result


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8008)
