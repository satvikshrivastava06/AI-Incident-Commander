"""
Simulation Engine — Pydantic Models (Steps 2.5, 2.9)
=======================================================
Structured input/output schemas for the simulation engine.

Why typed schemas instead of raw dicts?
---------------------------------------
A simulation engine is a REASONING engine — its outputs drive decisions
("should we add replicas?", "which services are in the blast zone?").
Typed schemas make those outputs self-documenting, validate them at the
boundary, and give consumers (the dashboard, the copilot, other engines)
a contract they can program against without guessing field names.

Learning Objective:
  Designing structured output schemas for a reasoning engine.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum

from pydantic import BaseModel, Field


# ── Enums ──────────────────────────────────────────────────────────────────

class PropagationStrategy(str, Enum):
    """How the failure spreads through the dependency graph."""
    BFS = "bfs"    # Breadth-first: level-by-level cascade (default)
    DFS = "dfs"    # Depth-first: follows one dependency chain to its end


class SeverityLevel(str, Enum):
    """Impact severity at a given node."""
    CRITICAL = "critical"   # Direct failure — the node itself
    HIGH = "high"           # 1 hop away — immediate dependents
    MEDIUM = "medium"       # 2 hops away
    LOW = "low"             # 3+ hops away
    NONE = "none"           # Not affected


# ── Request schemas ────────────────────────────────────────────────────────

class SimulationRequest(BaseModel):
    """Optional parameters for a failure simulation."""
    strategy: PropagationStrategy = Field(
        default=PropagationStrategy.BFS,
        description=(
            "Traversal strategy: 'bfs' simulates level-by-level cascade "
            "(realistic for most outages), 'dfs' follows one chain to its "
            "deepest point first."
        ),
    )
    max_depth: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description=(
            "Maximum propagation depth. None = unlimited (traverse the "
            "entire reachable subgraph). Set to 1 for direct dependents only."
        ),
    )


# ── Counterfactual / What-If schemas (Milestone 2.E) ───────────────────────

class CounterfactualRequest(BaseModel):
    """Request for a counterfactual (what-if) simulation."""
    current_replicas: dict[str, int] = Field(
        ..., description="Current replica count per service."
    )
    proposed_replicas: dict[str, int] = Field(
        ..., description="Proposed replica count per service (only changed services required)."
    )
    live_latencies: dict[str, float] | None = Field(
        default=None,
        description="Optional live p95 latencies from telemetry (ms). Overrides defaults.",
    )


class ServicePrediction(BaseModel):
    """Prediction for a single service under hypothetical replica count."""
    service_name: str
    current_replicas: int
    proposed_replicas: int
    latency: dict[str, float] = Field(
        ..., description="current_ms, predicted_ms, delta_ms, delta_pct"
    )
    cost: dict[str, float] = Field(
        ..., description="current_usd_month, predicted_usd_month, delta_usd_month, delta_pct"
    )
    availability: dict[str, float] = Field(
        ..., description="current, predicted, delta_pct, error_budget_remaining_pct"
    )
    meets_slo: bool
    recommendation: str  # "scale_up", "scale_down", "hold"


class CounterfactualSummary(BaseModel):
    """Aggregate summary across all services."""
    total_current_cost_usd_month: float
    total_predicted_cost_usd_month: float
    cost_delta_usd_month: float
    cost_delta_pct: float
    all_services_meet_slo: bool
    slo_compliant_count: int
    total_services: int
    target_availability_slo: float


class CounterfactualResult(BaseModel):
    """Complete output of a counterfactual simulation."""
    predictions: dict[str, ServicePrediction]
    summary: CounterfactualSummary
    simulated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the simulation was run (UTC).",
    )


# ── Response schemas ───────────────────────────────────────────────────────

class AffectedService(BaseModel):
    """One service in the blast zone of a simulated failure."""
    service_name: str = Field(
        ..., description="Name of the affected service."
    )
    depth: int = Field(
        ..., description=(
            "Hop distance from the failure origin.  "
            "0 = the failed service itself, 1 = direct dependent, etc."
        ),
    )
    severity: SeverityLevel = Field(
        ..., description="Estimated impact severity based on depth."
    )
    path_from_origin: list[str] = Field(
        ..., description=(
            "The dependency chain from the failed service to this one.  "
            "E.g. ['gateway', 'payment-service', 'postgres'] means "
            "gateway calls payment-service which calls postgres."
        ),
    )
    incoming_call_count: int = Field(
        default=0,
        description="Total inbound call count from all callers in the graph.",
    )
    avg_latency_from_parent_ms: float | None = Field(
        default=None,
        description=(
            "Average latency on the edge from this service's parent in "
            "the propagation path (from live telemetry)."
        ),
    )


class SimulationResult(BaseModel):
    """Complete output of a cascading failure simulation."""
    failed_service: str = Field(
        ..., description="The service that was simulated to fail."
    )
    strategy: PropagationStrategy = Field(
        ..., description="Traversal strategy used."
    )
    affected_services: list[AffectedService] = Field(
        ..., description=(
            "All services affected by the cascading failure, ordered by "
            "depth (closest first)."
        ),
    )
    total_affected: int = Field(
        ..., description="Number of services affected (including the origin)."
    )
    max_depth_reached: int = Field(
        ..., description="Deepest propagation depth in this simulation."
    )
    graph_node_count: int = Field(
        ..., description="Total nodes in the dependency graph at simulation time."
    )
    graph_edge_count: int = Field(
        ..., description="Total edges in the dependency graph at simulation time."
    )
    impact_summary: str = Field(
        ..., description="Human-readable summary of the simulation outcome."
    )
    simulated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        description="When the simulation was run (UTC).",
    )


class ServiceListResponse(BaseModel):
    """List of services available for simulation."""
    services: list[str] = Field(
        ..., description="Service names currently in the dependency graph."
    )
    count: int = Field(
        ..., description="Number of services."
    )

