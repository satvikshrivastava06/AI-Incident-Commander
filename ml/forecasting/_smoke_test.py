"""
Smoke test for all forecasting modules and Milestone 3.D - 3.E wiring.
Run from ml/forecasting/ with the project venv.
"""
import ast
import importlib.util
import os
import pathlib
import sys

sys.path.insert(0, os.path.dirname(__file__))

print("\n" + "=" * 60)
print("MILESTONE 3.D & 3.E — FULL SMOKE TEST (NO SKIPPING)")
print("=" * 60)

# ── 1. Synthetic data ──────────────────────────────────────────
print("\n[1] Synthetic data generation...")
from prophet_forecast import (
    PROPHET_AVAILABLE,
    PrometheusProPhetForecaster,
    SLO_THRESHOLDS,
    generate_synthetic_metrics,
    run_offline_forecast,
)

df = generate_synthetic_metrics("payment-service", "cpu_usage", hours=2.0, inject_spike=True)
print(f"    Shape: {df.shape}, last_y={df['y'].iloc[-1]:.2f}")
assert df.shape[0] > 0, "Empty dataframe!"
assert PROPHET_AVAILABLE, "Prophet MUST be installed!"
print("    OK (Prophet available)")

# ── 2. Prophet forecaster ──────────────────────────────────────
print("\n[2] Prophet forecaster...")
prophet_forecaster = PrometheusProPhetForecaster(forecast_minutes=15)
prophet_res = prophet_forecaster.fit_and_forecast(
    df, "payment-service", "cpu_usage", slo_threshold=SLO_THRESHOLDS["cpu_usage"]
)
print(
    f"    current={prophet_res.current_value:.2f}, max={prophet_res.predicted_max:.2f}, "
    f"trend={prophet_res.trend_direction}, slo_breach={prophet_res.will_breach_slo}"
)
prophet_dict = prophet_res.to_dict()
assert len(prophet_dict["forecast"]) > 0
print("    OK")

# ── 3. XGBoost forecaster ──────────────────────────────────────
print("\n[3] XGBoost regression forecaster...")
from xgboost_forecast import XGBOOST_AVAILABLE, fit_and_forecast

assert XGBOOST_AVAILABLE, "XGBoost MUST be installed!"
xgb_res = fit_and_forecast(
    df,
    "payment-service",
    "cpu_usage",
    n_steps=60,
    slo_threshold=SLO_THRESHOLDS["cpu_usage"],
)
print(f"    current={xgb_res.current_value:.2f}, max={xgb_res.predicted_max:.2f}")
print(f"    trend={xgb_res.trend_direction}, slo_breach={xgb_res.will_breach_slo}")
print(f"    MAE={xgb_res.test_mae:.3f}, R2={xgb_res.test_r2:.3f}")
top = [f["feature"] for f in xgb_res.top_features[:3]]
print(f"    top features={top}")
xgb_dict = xgb_res.to_dict()
assert "current_value" in xgb_dict
assert "forecast" in xgb_dict and len(xgb_dict["forecast"]) > 0
print("    OK")

# ── 4. TFT / SimpleAttentionForecaster ────────────────────────
print("\n[4] SimpleAttentionForecaster (TFT approximation)...")
from tft_forecast import fit_and_forecast_tft

result_tft = fit_and_forecast_tft(
    df,
    "payment-service",
    "cpu_usage",
    n_steps=60,
    slo_threshold=SLO_THRESHOLDS["cpu_usage"],
)
print(f"    model={result_tft.model_type}")
print(f"    current={result_tft.current_value:.2f}, max={result_tft.predicted_max:.2f}")
print(f"    trend={result_tft.trend_direction}, slo_breach={result_tft.will_breach_slo}")
print(f"    attention insights: {len(result_tft.attention_insights)}")
d = result_tft.to_dict()
assert "forecast" in d and len(d["forecast"]) > 0
print("    OK")

# ── 5. Multi-service batch ─────────────────────────────────────
print("\n[5] Multi-service batch run (Prophet)...")
results = run_offline_forecast(
    services=["payment-service", "redis"],
    metrics=["cpu_usage"],
    hours_history=2.0,
    forecast_minutes=15,
)
for svc, mr in results.items():
    for metric, r in mr.items():
        assert "error" not in r, f"Batch failed for {svc}/{metric}: {r.get('error')}"
        assert "current_value" in r
        print(f"    {svc}/{metric}: OK (max={r['predicted_max']:.2f})")
print("    OK")

# ── 6. Forecasting Engine FastAPI app ─────────────────────────
print("\n[6] Forecasting Engine FastAPI endpoints...")
os.environ.setdefault("API_KEY", "smoke-test-key")
fe_path = pathlib.Path(__file__).resolve().parents[2] / "backend" / "forecasting-engine" / "main.py"
spec_fe = importlib.util.spec_from_file_location("forecasting_engine_main", fe_path)
fe_mod = importlib.util.module_from_spec(spec_fe)
spec_fe.loader.exec_module(fe_mod)

from fastapi.testclient import TestClient

client = TestClient(fe_mod.app)
health_resp = client.get("/health")
assert health_resp.status_code == 200
health_data = health_resp.json()
assert health_data["models_available"]["prophet"] is True
assert health_data["models_available"]["xgboost"] is True
assert health_data["models_available"]["tft"] is True
print(f"    /health: {health_data['models_available']}")

cmp_resp = client.get(
    "/models/compare",
    params={"service": "payment-service", "metric": "cpu_usage"},
    headers={"X-API-Key": os.environ["API_KEY"]},
)
assert cmp_resp.status_code == 200
cmp_data = cmp_resp.json()
avail_models = [m["model"] for m in cmp_data["comparison"] if m["available"]]
assert set(avail_models) == {"prophet", "xgboost", "tft"}, f"Expected all 3 models, got {avail_models}"
print(f"    /models/compare: all 3 models available, recommended={cmp_data['recommended_model']}")
print("    OK")

# ── 7. Models.py schema check ─────────────────────────────────
print("\n[7] Incident model schema (symptoms + resolution fields)...")
models_src = pathlib.Path(__file__).resolve().parents[2] / "backend" / "incident-engine" / "models.py"
tree = ast.parse(models_src.read_text())
classes = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
incident_cls = classes.get("Incident")
assert incident_cls is not None, "Incident class not found in models.py"

field_names = []
for node in ast.walk(incident_cls):
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
        field_names.append(node.target.id)

assert "symptoms" in field_names, "symptoms field missing from Incident model!"
assert "resolution" in field_names, "resolution field missing from Incident model!"
print("    symptoms + resolution present in Incident model")

# ── 8. knowledge-graph/sync.py import check ───────────────────
print("\n[8] Knowledge graph sync module import...")
sync_path = pathlib.Path(__file__).resolve().parents[2] / "backend" / "knowledge-graph" / "sync.py"
spec = importlib.util.spec_from_file_location("sync", sync_path)
sync_mod = importlib.util.module_from_spec(spec)
os.environ.setdefault("POSTGRES_PASSWORD", "smoke-test-pass")
spec.loader.exec_module(sync_mod)

assert hasattr(sync_mod, "Neo4jKnowledgeGraphClient")
assert hasattr(sync_mod, "sync_resolved_incidents_to_neo4j")
assert hasattr(sync_mod, "push_single_incident")
print("    Neo4jKnowledgeGraphClient, sync_resolved_incidents_to_neo4j, push_single_incident OK")

print("\n" + "=" * 60)
print("ALL SMOKE TESTS PASSED (Prophet + XGBoost + TFT + 3.E)")
print("=" * 60)
