"""
Simulation Engine — Steps 2.4, 2.9
====================================
Simulates cascading failures across the service dependency graph AND
runs counterfactual "what-if" simulations for capacity planning.

CASCADING FAILURE SIMULATION (Step 2.4)
---------------------------------------
Given a service name, this engine fetches the live dependency graph,
then runs BFS or DFS from that node to discover every service that
would be affected by a failure — and at what depth (hop distance).

Why BFS by default?
-------------------
Real cascading failures propagate LEVEL BY LEVEL: if gateway goes
down, its DIRECT dependents (auth, payment, inventory, recommendation)
all feel it simultaneously before THEIR dependents do.  BFS naturally
models this "shockwave" pattern.  DFS is also available — it's useful
for finding the single LONGEST chain of failure propagation (e.g.
"what's the worst-case cascade depth?").

This is a STATIC simulation — it uses the graph structure and edge
weights (call counts, latency) as they exist right now, without
actually injecting any real fault.  Think of it as a read-only
"what if?" tool.

COUNTERFACTUAL SIMULATION (Step 2.9, Milestone 2.E)
----------------------------------------------------
Accepts "what-if" parameters (replica counts) and applies a heuristic
formula to estimate latency, cost, and availability deltas.

This is the BASIC version (Upgrade 3, basic) — it uses a deterministic
heuristic model. Stage 4 will upgrade this to ML-based prediction.

Exposes:
  - GET  /health                     -> liveness check (UNAUTHENTICATED)
  - POST /simulate/fail/{svc}        -> cascading failure simulation (X-API-Key)
  - GET  /services                   -> list simulatable services (X-API-Key)
  - POST /simulate/counterfactual    -> what-if capacity planning (X-API-Key)

Learning Objective:
  Graph traversal algorithms; simulating cascading failure.
  Parameterized "what-if" modeling; prediction vs. simulation.
"""

import logging
import os
from collections import deque
from datetime import datetime, timezone

import httpx
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from models import (
    AffectedService,
    CounterfactualRequest,
    CounterfactualResult,
    PropagationStrategy,
    ServiceListResponse,
    SeverityLevel,
    SimulationRequest,
    SimulationResult,
)

from counterfactual import run_counterfactual_simulation

load_dotenv()

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("simulation-engine")


# ── Configuration ──────────────────────────────────────────────────────────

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

DEPENDENCY_GRAPH_URL = os.getenv("DEPENDENCY_GRAPH_URL", "http://localhost:8006")


# ── FastAPI app ────────────────────────────────────────────────────────────

app = FastAPI(
    title="Simulation Engine",
    description=(
        "Cascading failure simulation over the live service dependency graph. "
        "Part of the AI Incident Commander digital twin."
    ),
    version="0.1.0",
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


# ── Graph fetching ─────────────────────────────────────────────────────────

async def fetch_graph() -> dict:
    """
    Fetch the current dependency graph from the dependency-graph service.

    Returns the standard {nodes: [...], edges: [...]} shape.
    Raises HTTPException if the graph service is unreachable.
    """
    async with httpx.AsyncClient() as client:
        try:
            resp = await client.get(
                f"{DEPENDENCY_GRAPH_URL}/graph",
                headers=OUTGOING_HEADERS,
                timeout=10.0,
            )
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as exc:
            logger.error("Dependency graph returned %s: %s", exc.response.status_code, exc.response.text)
            raise HTTPException(
                status_code=502,
                detail=f"Dependency graph service returned {exc.response.status_code}",
            )
        except httpx.ConnectError:
            logger.error("Cannot reach dependency graph service at %s", DEPENDENCY_GRAPH_URL)
            raise HTTPException(
                status_code=503,
                detail="Dependency graph service is unreachable",
            )


# ── Graph helpers ──────────────────────────────────────────────────────────

def build_adjacency(graph: dict) -> tuple[dict[str, list[str]], dict[str, set[str]], dict[tuple[str, str], dict]]:
    """
    Build adjacency structures from the flat {nodes, edges} graph.

    Returns:
        forward_adj  — {parent: [children]}  (who does this service call?)
        reverse_adj  — {child: {parents}}    (who calls this service?)
        edge_data    — {(source, target): {call_count, avg_latency_ms}}
    """
    forward_adj: dict[str, list[str]] = {}
    reverse_adj: dict[str, set[str]] = {}
    edge_data: dict[tuple[str, str], dict] = {}

    # Initialize every node (even isolated ones)
    for node in graph.get("nodes", []):
        name = node["id"]
        forward_adj.setdefault(name, [])
        reverse_adj.setdefault(name, set())

    for edge in graph.get("edges", []):
        src = edge["source"]
        tgt = edge["target"]
        forward_adj.setdefault(src, []).append(tgt)
        reverse_adj.setdefault(tgt, set()).add(src)
        edge_data[(src, tgt)] = {
            "call_count": edge.get("call_count", 0),
            "avg_latency_ms": edge.get("avg_latency_ms"),
        }

    return forward_adj, reverse_adj, edge_data


def depth_to_severity(depth: int) -> SeverityLevel:
    """
    Map hop distance from the failure origin to an impact severity.

    depth 0 = the failed service itself         -> CRITICAL
    depth 1 = direct dependents                 -> HIGH
    depth 2 = two hops away                     -> MEDIUM
    depth 3+ = distant ripple effects           -> LOW
    """
    if depth == 0:
        return SeverityLevel.CRITICAL
    elif depth == 1:
        return SeverityLevel.HIGH
    elif depth == 2:
        return SeverityLevel.MEDIUM
    else:
        return SeverityLevel.LOW


# ── Simulation algorithms ──────────────────────────────────────────────────

def simulate_bfs(
    origin: str,
    forward_adj: dict[str, list[str]],
    reverse_adj: dict[str, set[str]],
    edge_data: dict[tuple[str, str], dict],
    max_depth: int | None,
) -> list[AffectedService]:
    """
    Breadth-first cascading failure simulation.

    Starting from `origin`, explore all DOWNSTREAM services level by
    level.  "Downstream" here means services that `origin` CALLS
    (directly or transitively) — because if gateway dies, auth-service
    loses its caller, and if payment-service dies, postgres loses its
    primary consumer.

    But wait — failure propagation in microservices is actually
    BIDIRECTIONAL:
      - Forward (downstream): if I fail, services I call might seem
        fine, but services that call ME lose their dependency.
      - Reverse (upstream): my callers are directly impacted because
        their requests to me fail.

    We traverse REVERSE edges (upstream) because that models the real
    impact: "if payment-service dies, who directly DEPENDS on it and
    will break?"  The gateway calls payment-service, so gateway is
    affected.  Then who depends on gateway?  The frontend.  Etc.

    We ALSO include forward edges (downstream) because a service
    failure can cascade both ways — e.g. if payment-service dies, its
    background jobs to postgres also stop, which might cause queue
    buildup.
    """
    affected: list[AffectedService] = []
    visited: dict[str, int] = {}  # service -> depth
    parent_map: dict[str, str | None] = {origin: None}  # for path reconstruction

    queue: deque[tuple[str, int]] = deque()
    queue.append((origin, 0))
    visited[origin] = 0

    while queue:
        current, depth = queue.popleft()

        # Respect max_depth
        if max_depth is not None and depth > max_depth:
            continue

        # Calculate incoming call count for this service
        callers = reverse_adj.get(current, set())
        incoming_calls = sum(
            edge_data.get((caller, current), {}).get("call_count", 0)
            for caller in callers
        )

        # Latency from parent in the propagation path
        parent = parent_map.get(current)
        parent_latency = None
        if parent is not None:
            parent_edge = edge_data.get((parent, current)) or edge_data.get((current, parent))
            if parent_edge:
                parent_latency = parent_edge.get("avg_latency_ms")

        # Reconstruct path from origin to current
        path = _reconstruct_path(current, parent_map)

        affected.append(AffectedService(
            service_name=current,
            depth=depth,
            severity=depth_to_severity(depth),
            path_from_origin=path,
            incoming_call_count=incoming_calls,
            avg_latency_from_parent_ms=parent_latency,
        ))

        # Explore neighbors (both directions for full blast radius)
        next_depth = depth + 1
        if max_depth is not None and next_depth > max_depth:
            continue

        # Services that CALL current (they lose their dependency)
        for caller in reverse_adj.get(current, set()):
            if caller not in visited:
                visited[caller] = next_depth
                parent_map[caller] = current
                queue.append((caller, next_depth))

        # Services that current CALLS (they lose their caller/consumer)
        for callee in forward_adj.get(current, []):
            if callee not in visited:
                visited[callee] = next_depth
                parent_map[callee] = current
                queue.append((callee, next_depth))

    return affected


def simulate_dfs(
    origin: str,
    forward_adj: dict[str, list[str]],
    reverse_adj: dict[str, set[str]],
    edge_data: dict[tuple[str, str], dict],
    max_depth: int | None,
) -> list[AffectedService]:
    """
    Depth-first cascading failure simulation.

    Follows one dependency chain to its deepest point before
    backtracking.  Useful for finding the worst-case cascade depth.
    Results are sorted by depth after traversal for consistency.
    """
    affected: list[AffectedService] = []
    visited: dict[str, int] = {}
    parent_map: dict[str, str | None] = {origin: None}

    stack: list[tuple[str, int]] = [(origin, 0)]

    while stack:
        current, depth = stack.pop()

        if current in visited:
            continue
        if max_depth is not None and depth > max_depth:
            continue

        visited[current] = depth

        callers = reverse_adj.get(current, set())
        incoming_calls = sum(
            edge_data.get((caller, current), {}).get("call_count", 0)
            for caller in callers
        )

        parent = parent_map.get(current)
        parent_latency = None
        if parent is not None:
            parent_edge = edge_data.get((parent, current)) or edge_data.get((current, parent))
            if parent_edge:
                parent_latency = parent_edge.get("avg_latency_ms")

        path = _reconstruct_path(current, parent_map)

        affected.append(AffectedService(
            service_name=current,
            depth=depth,
            severity=depth_to_severity(depth),
            path_from_origin=path,
            incoming_call_count=incoming_calls,
            avg_latency_from_parent_ms=parent_latency,
        ))

        next_depth = depth + 1
        if max_depth is not None and next_depth > max_depth:
            continue

        for caller in reverse_adj.get(current, set()):
            if caller not in visited:
                parent_map.setdefault(caller, current)
                stack.append((caller, next_depth))

        for callee in forward_adj.get(current, []):
            if callee not in visited:
                parent_map.setdefault(callee, current)
                stack.append((callee, next_depth))

    # Sort by depth for consistent output
    affected.sort(key=lambda a: (a.depth, a.service_name))
    return affected


def _reconstruct_path(target: str, parent_map: dict[str, str | None]) -> list[str]:
    """Walk parent_map backwards to build the path from origin to target."""
    path = []
    current: str | None = target
    while current is not None:
        path.append(current)
        current = parent_map.get(current)
    path.reverse()
    return path


def build_impact_summary(
    failed_service: str,
    affected: list[AffectedService],
    total_nodes: int,
) -> str:
    """Generate a human-readable impact summary."""
    total = len(affected)
    if total <= 1:
        return (
            f"Simulated failure of '{failed_service}': no other services affected. "
            f"This service appears isolated in the current dependency graph."
        )

    pct = round((total / total_nodes) * 100) if total_nodes > 0 else 0
    max_depth = max(a.depth for a in affected)

    critical = sum(1 for a in affected if a.severity == SeverityLevel.CRITICAL)
    high = sum(1 for a in affected if a.severity == SeverityLevel.HIGH)
    medium = sum(1 for a in affected if a.severity == SeverityLevel.MEDIUM)
    low = sum(1 for a in affected if a.severity == SeverityLevel.LOW)

    parts = []
    if critical:
        parts.append(f"{critical} critical")
    if high:
        parts.append(f"{high} high")
    if medium:
        parts.append(f"{medium} medium")
    if low:
        parts.append(f"{low} low")

    severity_breakdown = ", ".join(parts)

    return (
        f"Simulated failure of '{failed_service}' would affect "
        f"{total} of {total_nodes} services ({pct}%) across {max_depth} "
        f"hop{'s' if max_depth != 1 else ''}. "
        f"Severity breakdown: {severity_breakdown}."
    )


# ── Routes ─────────────────────────────────────────────────────────────────

@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "service": "simulation-engine",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/services", response_model=ServiceListResponse, dependencies=[Depends(verify_api_key)])
async def list_services():
    """List all services available for failure simulation."""
    graph = await fetch_graph()
    names = sorted(n["id"] for n in graph.get("nodes", []))
    return ServiceListResponse(services=names, count=len(names))


@app.post(
    "/simulate/fail/{service}",
    response_model=SimulationResult,
    dependencies=[Depends(verify_api_key)],
)
async def simulate_failure(service: str, params: SimulationRequest | None = None):
    """
    Simulate a cascading failure starting from the given service.

    Fetches the current dependency graph, then runs BFS or DFS from
    the specified service to discover all affected services and their
    estimated severity based on hop distance.

    Path parameter:
        service — the service to simulate failing (e.g. "payment-service")

    Request body (optional):
        strategy  — "bfs" (default) or "dfs"
        max_depth — limit propagation depth (default: unlimited)
    """
    if params is None:
        params = SimulationRequest()

    # 1. Fetch the live dependency graph
    graph = await fetch_graph()
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    all_service_names = {n["id"] for n in nodes}

    # 2. Validate the target service exists
    if service not in all_service_names:
        raise HTTPException(
            status_code=404,
            detail=(
                f"Service '{service}' not found in the dependency graph. "
                f"Available services: {sorted(all_service_names)}"
            ),
        )

    # 3. Build adjacency structures
    forward_adj, reverse_adj, edge_data = build_adjacency(graph)

    # 4. Run the simulation
    if params.strategy == PropagationStrategy.BFS:
        affected = simulate_bfs(
            origin=service,
            forward_adj=forward_adj,
            reverse_adj=reverse_adj,
            edge_data=edge_data,
            max_depth=params.max_depth,
        )
    else:
        affected = simulate_dfs(
            origin=service,
            forward_adj=forward_adj,
            reverse_adj=reverse_adj,
            edge_data=edge_data,
            max_depth=params.max_depth,
        )

    # 5. Build result
    max_depth_reached = max((a.depth for a in affected), default=0)
    summary = build_impact_summary(service, affected, len(nodes))

    logger.info(
        "Simulation complete: %s failure -> %d/%d services affected (max depth %d)",
        service, len(affected), len(nodes), max_depth_reached,
    )

    return SimulationResult(
        failed_service=service,
        strategy=params.strategy,
        affected_services=affected,
        total_affected=len(affected),
        max_depth_reached=max_depth_reached,
        graph_node_count=len(nodes),
        graph_edge_count=len(edges),
        impact_summary=summary,
    )


# ── Counterfactual / What-If Endpoint (Milestone 2.E) ────────────────────────

@app.post(
    "/simulate/counterfactual",
    response_model=CounterfactualResult,
    dependencies=[Depends(verify_api_key)],
)
async def simulate_counterfactual(request: CounterfactualRequest):
    """
    Run a counterfactual "what-if" simulation for capacity planning.

    Given current replica counts and proposed changes, estimates the impact
    on latency, cost, and availability using a heuristic model.

    Request body:
        current_replicas  — Required: {service_name: replica_count} for all services
        proposed_replicas — Required: {service_name: replica_count} for changed services only
        live_latencies    — Optional: {service_name: p95_latency_ms} from telemetry

    Returns:
        Per-service predictions + aggregate summary with SLO compliance.
    """
    logger.info(
        "Counterfactual simulation requested: %d current, %d proposed changes",
        len(request.current_replicas), len(request.proposed_replicas)
    )

    try:
        result = run_counterfactual_simulation(
            current_replicas=request.current_replicas,
            proposed_changes=request.proposed_replicas,
            live_latencies=request.live_latencies,
        )
        return CounterfactualResult(
            predictions=result["predictions"],
            summary=result["summary"],
        )
    except Exception as exc:
        logger.error("Counterfactual simulation failed: %s", exc)
        raise HTTPException(status_code=500, detail=f"Simulation error: {exc}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8009)

