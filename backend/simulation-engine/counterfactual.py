"""
Counterfactual Simulation Engine — Milestone 2.E (Step 2.9)
==============================================================
Accepts "what-if" parameters (replica counts, resource limits) and applies
a heuristic formula to estimate latency, cost, and availability deltas.

This is the BASIC version (Upgrade 3, basic) — it uses a deterministic
heuristic model. Stage 4 will upgrade this to ML-based prediction
(using Temporal GNNs, economic optimization, etc.).

Why a heuristic first?
----------------------
- Fast to implement, easy to validate, interpretable
- Gives us a baseline to beat with ML later
- The math is explicit: you can explain *why* the prediction is X
- No training data required — works from day one

HEURISTIC MODEL
---------------
For each service, we model:

1. LATENCY (p95):
   - Base latency from live telemetry
   - Scales inversely with replica count (Amdahl-style with contention)
   - Formula: latency = base_latency / (replicas ^ 0.7) + contention_overhead
   - Contention overhead grows with replicas (diminishing returns)

2. COST:
   - Linear in replica count: cost = replicas * unit_cost_per_replica
   - Unit costs are configurable per service (CPU/memory profile)

3. AVAILABILITY:
   - Modeled as: availability = 1 - (failure_probability / replicas)
   - Assumes independent failures; more replicas = higher availability
   - SLO target (e.g., 99.95%) used to compute error budget remaining

Key assumptions (documented so we can relax them later):
- Replicas are homogeneous (same CPU/memory)
- No cross-service contention (each service scaled independently)
- Traffic splits evenly across replicas (perfect load balancing)
- Failure probability per replica is constant (0.1% per hour default)

Learning Objective:
  Parameterized "what-if" modeling; prediction vs. simulation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

# ── Service-specific configuration ───────────────────────────────────────────

# Base unit costs (USD/month per replica) — rough AWS/GCP equivalents
# These can be overridden via environment variables or config file
SERVICE_COSTS: dict[str, float] = {
    "gateway": 45.0,              # t3.medium-ish
    "auth-service": 35.0,         # t3.small-ish
    "payment-service": 60.0,      # t3.large-ish (DB connections, crypto)
    "inventory-service": 40.0,    # t3.medium-ish
    "recommendation-service": 80.0,  # r5.large-ish (ML model in memory)
    "notification-service": 25.0, # t3.small-ish
    "postgres": 120.0,            # db.r6g.large (managed)
    "redis": 80.0,                # cache.r6g.large (managed)
    "rabbitmq": 50.0,             # mq.m5.large (managed)
}

# Base p95 latency per service (ms) — from live telemetry when available
# Fallback defaults for cold start
BASE_LATENCY_MS: dict[str, float] = {
    "gateway": 15.0,
    "auth-service": 25.0,
    "payment-service": 120.0,
    "inventory-service": 30.0,
    "recommendation-service": 200.0,
    "notification-service": 10.0,
    "postgres": 5.0,
    "redis": 2.0,
    "rabbitmq": 8.0,
}

# Failure probability per replica per hour (independent failures)
FAILURE_RATE_PER_HOUR: float = 0.001  # 0.1% per hour

# Contention exponent: latency scales as 1 / (replicas ^ contention_exponent)
# 1.0 = perfect linear scaling, <1.0 = diminishing returns due to contention
CONTENTION_EXPONENT: float = 0.7

# Fixed overhead per replica (ms) — coordination, health checks, etc.
OVERHEAD_PER_REPLICA_MS: float = 1.0

# Target availability SLO (fraction)
TARGET_AVAILABILITY: float = 0.9995  # 99.95%


@dataclass
class ServiceConfig:
    """Per-service configuration for counterfactual modeling."""
    name: str
    current_replicas: int
    base_latency_ms: float
    unit_cost_usd_month: float
    failure_rate_per_hour: float = FAILURE_RATE_PER_HOUR


@dataclass
class CounterfactualPrediction:
    """Prediction for a single service under a hypothetical replica count."""
    service_name: str
    proposed_replicas: int
    current_replicas: int

    # Latency predictions
    current_latency_ms: float
    predicted_latency_ms: float
    latency_delta_ms: float
    latency_delta_pct: float

    # Cost predictions
    current_cost_usd_month: float
    predicted_cost_usd_month: float
    cost_delta_usd_month: float
    cost_delta_pct: float

    # Availability predictions
    current_availability: float
    predicted_availability: float
    availability_delta_pct: float
    error_budget_remaining_pct: float  # vs 99.95% SLO

    # Overall assessment
    meets_slo: bool
    recommendation: str  # "scale_up", "scale_down", "hold"


def calculate_latency(base_latency: float, replicas: int) -> float:
    """
    Heuristic latency model.

    Amdahl-style with contention:
    latency = base / (replicas ^ exponent) + overhead * replicas

    This captures:
    - Parallel speedup (denominator)
    - Coordination overhead (numerator overhead term)
    """
    if replicas <= 0:
        return float('inf')

    parallel_part = base_latency / (replicas ** CONTENTION_EXPONENT)
    overhead = OVERHEAD_PER_REPLICA_MS * replicas
    return parallel_part + overhead


def calculate_availability(replicas: int, failure_rate: float = FAILURE_RATE_PER_HOUR) -> float:
    """
    Availability model assuming independent replica failures.

    System is UP if at least 1 replica is UP.
    P(all down) = failure_rate ^ replicas
    Availability = 1 - P(all down)

    For small failure_rate, this approximates to:
    availability ≈ 1 - (failure_rate * replicas) for very small rates
    but the exact formula is more accurate.
    """
    if replicas <= 0:
        return 0.0
    prob_all_down = failure_rate ** replicas
    return 1.0 - prob_all_down


def calculate_cost(replicas: int, unit_cost: float) -> float:
    """Linear cost model."""
    return replicas * unit_cost


def predict_for_service(
    config: ServiceConfig,
    proposed_replicas: int,
) -> CounterfactualPrediction:
    """Generate a full counterfactual prediction for one service."""
    # Current state
    current_latency = calculate_latency(config.base_latency_ms, config.current_replicas)
    current_cost = calculate_cost(config.current_replicas, config.unit_cost_usd_month)
    current_avail = calculate_availability(config.current_replicas, config.failure_rate_per_hour)

    # Proposed state
    predicted_latency = calculate_latency(config.base_latency_ms, proposed_replicas)
    predicted_cost = calculate_cost(proposed_replicas, config.unit_cost_usd_month)
    predicted_avail = calculate_availability(proposed_replicas, config.failure_rate_per_hour)

    # Deltas
    latency_delta = predicted_latency - current_latency
    latency_delta_pct = (latency_delta / current_latency * 100) if current_latency > 0 else 0

    cost_delta = predicted_cost - current_cost
    cost_delta_pct = (cost_delta / current_cost * 100) if current_cost > 0 else 0

    avail_delta_pct = (predicted_avail - current_avail) * 100

    # Error budget remaining (vs 99.95% SLO)
    # Error budget = 1 - availability, so remaining = SLO - current_error_budget
    current_error_budget = 1 - current_avail
    target_error_budget = 1 - TARGET_AVAILABILITY
    error_budget_remaining = target_error_budget - current_error_budget
    error_budget_remaining_pct = (error_budget_remaining / target_error_budget * 100) if target_error_budget > 0 else 0

    # SLO check
    meets_slo = predicted_avail >= TARGET_AVAILABILITY

    # Simple recommendation logic
    if not meets_slo and proposed_replicas > config.current_replicas:
        recommendation = "scale_up"
    elif meets_slo and predicted_latency < current_latency * 0.9 and proposed_replicas < config.current_replicas:
        recommendation = "scale_down"
    elif meets_slo and cost_delta < 0:
        recommendation = "scale_down"  # saving money while meeting SLO
    else:
        recommendation = "hold"

    return CounterfactualPrediction(
        service_name=config.name,
        proposed_replicas=proposed_replicas,
        current_replicas=config.current_replicas,
        current_latency_ms=current_latency,
        predicted_latency_ms=predicted_latency,
        latency_delta_ms=latency_delta,
        latency_delta_pct=latency_delta_pct,
        current_cost_usd_month=current_cost,
        predicted_cost_usd_month=predicted_cost,
        cost_delta_usd_month=cost_delta,
        cost_delta_pct=cost_delta_pct,
        current_availability=current_avail,
        predicted_availability=predicted_avail,
        availability_delta_pct=avail_delta_pct,
        error_budget_remaining_pct=error_budget_remaining_pct,
        meets_slo=meets_slo,
        recommendation=recommendation,
    )


def build_service_configs(
    current_replicas: dict[str, int],
    live_latencies: dict[str, float] | None = None,
) -> dict[str, ServiceConfig]:
    """
    Build ServiceConfig objects from current state.

    Args:
        current_replicas: {service_name: replica_count}
        live_latencies: Optional {service_name: p95_latency_ms} from telemetry
                       If provided, overrides BASE_LATENCY_MS defaults.
    """
    configs = {}
    latencies = live_latencies or {}

    for service, replicas in current_replicas.items():
        base_latency = latencies.get(service, BASE_LATENCY_MS.get(service, 50.0))
        unit_cost = SERVICE_COSTS.get(service, 50.0)

        configs[service] = ServiceConfig(
            name=service,
            current_replicas=replicas,
            base_latency_ms=base_latency,
            unit_cost_usd_month=unit_cost,
        )

    return configs


def run_counterfactual_simulation(
    current_replicas: dict[str, int],
    proposed_changes: dict[str, int],
    live_latencies: dict[str, float] | None = None,
) -> dict[str, Any]:
    """
    Main entry point: run counterfactual simulation for multiple services.

    Args:
        current_replicas: Current replica count per service
        proposed_changes: Proposed replica count per service (only changed services needed)
        live_latencies: Optional live p95 latencies from telemetry

    Returns:
        Dict with predictions per service + aggregate summary
    """
    configs = build_service_configs(current_replicas, live_latencies)

    predictions = {}
    total_current_cost = 0.0
    total_predicted_cost = 0.0
    all_meet_slo = True

    for service, config in configs.items():
        proposed = proposed_changes.get(service, config.current_replicas)
        pred = predict_for_service(config, proposed)
        predictions[service] = pred

        total_current_cost += pred.current_cost_usd_month
        total_predicted_cost += pred.predicted_cost_usd_month

        if not pred.meets_slo:
            all_meet_slo = False

    # Aggregate summary
    cost_delta = total_predicted_cost - total_current_cost
    cost_delta_pct = (cost_delta / total_current_cost * 100) if total_current_cost > 0 else 0

    # Overall SLO compliance
    slo_compliant_services = sum(1 for p in predictions.values() if p.meets_slo)
    total_services = len(predictions)

    return {
        "predictions": {
            service: {
                "service_name": p.service_name,
                "current_replicas": p.current_replicas,
                "proposed_replicas": p.proposed_replicas,
                "latency": {
                    "current_ms": round(p.current_latency_ms, 2),
                    "predicted_ms": round(p.predicted_latency_ms, 2),
                    "delta_ms": round(p.latency_delta_ms, 2),
                    "delta_pct": round(p.latency_delta_pct, 1),
                },
                "cost": {
                    "current_usd_month": round(p.current_cost_usd_month, 2),
                    "predicted_usd_month": round(p.predicted_cost_usd_month, 2),
                    "delta_usd_month": round(p.cost_delta_usd_month, 2),
                    "delta_pct": round(p.cost_delta_pct, 1),
                },
                "availability": {
                    "current": round(p.current_availability, 6),
                    "predicted": round(p.predicted_availability, 6),
                    "delta_pct": round(p.availability_delta_pct, 4),
                    "error_budget_remaining_pct": round(p.error_budget_remaining_pct, 1),
                },
                "meets_slo": p.meets_slo,
                "recommendation": p.recommendation,
            }
            for service, p in predictions.items()
        },
        "summary": {
            "total_current_cost_usd_month": round(total_current_cost, 2),
            "total_predicted_cost_usd_month": round(total_predicted_cost, 2),
            "cost_delta_usd_month": round(cost_delta, 2),
            "cost_delta_pct": round(cost_delta_pct, 1),
            "all_services_meet_slo": all_meet_slo,
            "slo_compliant_count": slo_compliant_services,
            "total_services": total_services,
            "target_availability_slo": TARGET_AVAILABILITY,
        },
    }


# ── Demo / testing ───────────────────────────────────────────────────────────

if __name__ == "__main__":
    import json

    # Demo: current state (from Kubernetes or manual input)
    current = {
        "gateway": 3,
        "auth-service": 2,
        "payment-service": 2,
        "inventory-service": 2,
        "recommendation-service": 2,
        "notification-service": 1,
        "postgres": 1,   # primary only (read replicas handled separately)
        "redis": 2,
        "rabbitmq": 1,
    }

    # Live telemetry latencies (optional - would come from Prometheus)
    live_latencies = {
        "gateway": 12.5,
        "auth-service": 22.0,
        "payment-service": 145.0,
        "inventory-service": 28.0,
        "recommendation-service": 210.0,
        "notification-service": 8.0,
        "postgres": 4.5,
        "redis": 1.8,
        "rabbitmq": 6.0,
    }

    # Proposed changes: scale payment-service to 4, redis to 3
    proposed = {
        "payment-service": 4,
        "redis": 3,
    }

    result = run_counterfactual_simulation(current, proposed, live_latencies)
    print(json.dumps(result, indent=2))