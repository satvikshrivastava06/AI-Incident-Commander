"""
Structural Causal Model for Service Dependencies — Step 3.6
============================================================
Defines a Structural Causal Model (SCM) for the Incident Commander's
microservice architecture using DoWhy.

Why causal modeling?
--------------------
Correlation-based root cause analysis (Milestones 3.A) tells you which
features are *associated* with incidents.  Causal analysis answers a
fundamentally different question: "Would the payment failure have
happened if Redis hadn't gone down?"

That distinction — correlation vs. causation — is the single most
important concept in data-driven incident response.  A correlational
model might notice that *every time* payment-service fails, Redis
latency is elevated.  But the causal question is: does Redis *cause*
the payment failure (via the cache layer), or do both symptoms share
an upstream cause (e.g., a network partition)?

The answer changes what you actually do:
  - If Redis causes the failure: scale/restart Redis.
  - If both are effects of a network issue: fix the network.

Structural Causal Models formalize this with:
  1. A directed acyclic graph (DAG) representing cause → effect.
  2. Structural equations defining HOW each variable is determined
     by its parents + noise.
  3. The do-calculus — a formal system for answering interventional
     ("what if we SET Redis latency to 0?") and counterfactual
     ("would payment have failed IF Redis hadn't crashed?") questions,
     WITHOUT actually running the experiment.

Our Architecture DAG
--------------------
Based on the actual service topology discovered by the Dependency Graph
Builder (backend/dependency-graph/builder.py), the causal structure is:

    gateway → auth-service → postgres
    gateway → payment-service → postgres
    gateway → inventory-service → postgres
    gateway → recommendation-service → redis
    payment-service → redis
    inventory-service → redis

In causal terms:
  - Redis latency *causes* payment-service latency (via cache misses
    forcing DB fallback).
  - Postgres latency *causes* service latency for auth, payment,
    inventory (data store dependency).
  - Gateway latency is an *effect* of downstream service latencies
    (it fans out and waits for responses).

This file defines the SCM, generates synthetic observational data for
testing, and provides methods to run do-calculus interventions.

Learning Objective:
  Causal DAGs; correlation vs. causation; structural causal models
  with DoWhy; the do-operator.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import networkx as nx
import numpy as np
import pandas as pd

try:
    import dowhy
    from dowhy import CausalModel
    DOWHY_AVAILABLE = True
except ImportError:
    DOWHY_AVAILABLE = False

logger = logging.getLogger("causal-scm")

# ── Service Architecture Constants ─────────────────────────────────────────
#
# These mirror the actual services discovered by the dependency graph
# builder.  The causal direction is: upstream infrastructure problems
# CAUSE downstream service degradation.

SERVICES = [
    "redis",
    "postgres",
    "auth-service",
    "payment-service",
    "inventory-service",
    "recommendation-service",
    "notification-service",
    "gateway",
]

# Causal edges: (cause, effect)
# Reads as: "degradation in <cause> causally increases latency/errors in <effect>"
CAUSAL_EDGES = [
    # Infrastructure → services (root causes propagate upward)
    ("redis", "payment-service"),         # Cache miss → DB fallback → higher latency
    ("redis", "recommendation-service"),  # Cache miss → stale/slow recommendations
    ("redis", "inventory-service"),       # Cache miss → direct DB reads
    ("postgres", "auth-service"),         # DB slow → auth slow
    ("postgres", "payment-service"),      # DB slow → payment slow
    ("postgres", "inventory-service"),    # DB slow → inventory slow
    # Services → gateway (gateway aggregates downstream latency)
    ("auth-service", "gateway"),
    ("payment-service", "gateway"),
    ("inventory-service", "gateway"),
    ("recommendation-service", "gateway"),
    # Cross-service dependencies
    ("auth-service", "payment-service"),  # Auth failure → payment can't verify identity
]

# Baseline metrics per service (mean latency in ms under normal conditions)
BASELINE_LATENCY_MS = {
    "redis": 2.0,
    "postgres": 5.0,
    "auth-service": 25.0,
    "payment-service": 120.0,
    "inventory-service": 30.0,
    "recommendation-service": 200.0,
    "notification-service": 10.0,
    "gateway": 15.0,
}

# Noise standard deviation per service (how much natural variation exists)
NOISE_STD = {
    "redis": 0.5,
    "postgres": 1.5,
    "auth-service": 5.0,
    "payment-service": 20.0,
    "inventory-service": 6.0,
    "recommendation-service": 40.0,
    "notification-service": 2.0,
    "gateway": 3.0,
}

# Causal coefficients: how much a 1ms increase in the cause's latency
# increases the effect's latency.  These encode the STRENGTH of causal
# relationships.  A coefficient of 0.8 for (redis → payment) means
# "for every 1ms Redis slows down, payment-service gets 0.8ms slower."
CAUSAL_COEFFICIENTS = {
    ("redis", "payment-service"): 0.8,
    ("redis", "recommendation-service"): 0.6,
    ("redis", "inventory-service"): 0.4,
    ("postgres", "auth-service"): 0.7,
    ("postgres", "payment-service"): 0.5,
    ("postgres", "inventory-service"): 0.6,
    ("auth-service", "gateway"): 0.3,
    ("payment-service", "gateway"): 0.4,
    ("inventory-service", "gateway"): 0.2,
    ("recommendation-service", "gateway"): 0.1,
    ("auth-service", "payment-service"): 0.3,
}


@dataclass
class StructuralCausalModel:
    """
    Defines the causal structure of the Incident Commander service
    architecture.

    The SCM has three components:
    1. A causal DAG (which services causally affect which others)
    2. Structural equations (HOW causes produce effects)
    3. Noise distributions (background variation unrelated to causes)

    This can generate synthetic observational data that respects the
    causal structure, which is essential for:
    - Testing causal inference algorithms
    - Validating that interventional queries give sensible answers
    - Building intuition about causal reasoning
    """
    services: List[str] = field(default_factory=lambda: list(SERVICES))
    edges: List[Tuple[str, str]] = field(default_factory=lambda: list(CAUSAL_EDGES))
    baselines: Dict[str, float] = field(default_factory=lambda: dict(BASELINE_LATENCY_MS))
    noise_std: Dict[str, float] = field(default_factory=lambda: dict(NOISE_STD))
    coefficients: Dict[Tuple[str, str], float] = field(
        default_factory=lambda: dict(CAUSAL_COEFFICIENTS)
    )

    def __post_init__(self):
        """Validate DAG structure on construction."""
        self._dag = nx.DiGraph()
        self._dag.add_nodes_from(self.services)
        self._dag.add_edges_from(self.edges)

        if not nx.is_directed_acyclic_graph(self._dag):
            raise ValueError(
                "Causal graph contains cycles!  Causal DAGs must be acyclic. "
                "Check the edge list for circular dependencies."
            )

        # Topological order is essential: we must generate parent values
        # BEFORE child values so the structural equations can reference
        # their actual parent values.
        self._topo_order = list(nx.topological_sort(self._dag))
        logger.info(
            "SCM initialized: %d nodes, %d edges, topological order: %s",
            len(self.services), len(self.edges), self._topo_order
        )

    @property
    def dag(self) -> nx.DiGraph:
        """Return the underlying causal DAG."""
        return self._dag

    @property
    def topological_order(self) -> List[str]:
        """Return the topological sort order."""
        return self._topo_order

    def get_parents(self, service: str) -> List[str]:
        """Get the direct causal parents of a service."""
        return list(self._dag.predecessors(service))

    def get_children(self, service: str) -> List[str]:
        """Get the direct causal children of a service."""
        return list(self._dag.successors(service))

    def get_ancestors(self, service: str) -> set:
        """Get ALL upstream causes (transitive)."""
        return nx.ancestors(self._dag, service)

    def get_descendants(self, service: str) -> set:
        """Get ALL downstream effects (transitive)."""
        return nx.descendants(self._dag, service)

    # ── Structural Equations ───────────────────────────────────────────

    def structural_equation(
        self,
        service: str,
        parent_values: Dict[str, float],
        noise: float,
    ) -> float:
        """
        The structural equation for a single service.

        latency(service) = baseline
                         + Σ (coefficient * parent_latency)
                         + noise

        This is a LINEAR SCM — the simplest possible form.  Real systems
        are non-linear (latency doesn't scale linearly with load), but
        linear SCMs are:
        1. Analytically tractable (closed-form solutions)
        2. Easy to interpret (each coefficient has a direct meaning)
        3. Sufficient for the causal STRUCTURE we're learning

        DoWhy can handle non-linear SCMs too, but start simple.
        """
        value = self.baselines.get(service, 10.0)

        for parent in self.get_parents(service):
            coeff = self.coefficients.get((parent, service), 0.0)
            parent_val = parent_values.get(parent, 0.0)
            # The causal effect is the coefficient times the DEVIATION
            # from baseline (not the absolute value).
            parent_deviation = parent_val - self.baselines.get(parent, 0.0)
            value += coeff * parent_deviation

        value += noise
        # Latency can't be negative
        return max(value, 0.1)

    # ── Data Generation ────────────────────────────────────────────────

    def generate_observational_data(
        self,
        n_samples: int = 1000,
        random_state: int = 42,
        inject_fault: Optional[Dict[str, float]] = None,
    ) -> pd.DataFrame:
        """
        Generate synthetic observational data from the SCM.

        Each row represents one "observation" (a snapshot of all service
        latencies at a point in time).  The data RESPECTS the causal
        structure: if Redis latency spikes, payment-service latency will
        spike too (modulated by the causal coefficient + noise).

        Parameters
        ----------
        n_samples : int
            Number of observations to generate.
        random_state : int
            Seed for reproducibility.
        inject_fault : dict, optional
            Force specific services to elevated latency values.
            E.g., {"redis": 50.0} simulates a Redis fault where its
            latency jumps to 50ms.  The causal effects propagate
            through the structural equations automatically.

        Returns
        -------
        pd.DataFrame
            One column per service (latency in ms), n_samples rows.
        """
        rng = np.random.default_rng(random_state)
        data = {svc: np.zeros(n_samples) for svc in self.services}

        for i in range(n_samples):
            sample_values = {}

            for service in self._topo_order:
                noise = rng.normal(0, self.noise_std.get(service, 1.0))

                # Check if this service has a fault injected
                if inject_fault and service in inject_fault:
                    # For fault injection: use elevated value for a
                    # fraction of samples to create a mix of normal
                    # and faulty observations.
                    if i < n_samples * 0.3:  # 30% of samples are faulty
                        sample_values[service] = inject_fault[service] + abs(noise)
                    else:
                        sample_values[service] = self.structural_equation(
                            service, sample_values, noise
                        )
                else:
                    sample_values[service] = self.structural_equation(
                        service, sample_values, noise
                    )

            for svc, val in sample_values.items():
                data[svc][i] = val

        df = pd.DataFrame(data)
        logger.info(
            "Generated %d observational samples (%d services)",
            n_samples, len(self.services)
        )
        return df

    def generate_incident_dataset(
        self,
        n_normal: int = 700,
        n_incidents: int = 300,
        fault_services: Optional[List[str]] = None,
        random_state: int = 42,
    ) -> pd.DataFrame:
        """
        Generate a dataset mixing normal operations and incidents,
        suitable for causal inference.

        Creates a binary treatment variable for each potential root
        cause service (1 = that service was degraded, 0 = normal) and
        an outcome variable (overall system health score).

        Parameters
        ----------
        n_normal : int
            Number of normal (non-incident) observations.
        n_incidents : int
            Number of incident observations.
        fault_services : list of str, optional
            Services to degrade during incidents.  Defaults to
            ["redis", "postgres"] (the most common root causes).
        random_state : int
            Seed for reproducibility.

        Returns
        -------
        pd.DataFrame
            Columns: one per service latency, plus treatment and outcome.
        """
        rng = np.random.default_rng(random_state)

        if fault_services is None:
            fault_services = ["redis", "postgres"]

        # Generate normal data
        normal_data = self.generate_observational_data(
            n_samples=n_normal,
            random_state=random_state,
        )
        normal_data["is_incident"] = 0
        for svc in fault_services:
            normal_data[f"{svc}_degraded"] = 0

        # Generate incident data — each incident randomly degrades one
        # of the fault services
        incident_frames = []
        for i in range(n_incidents):
            fault_svc = rng.choice(fault_services)
            # Fault magnitude: 5x to 20x baseline latency
            fault_magnitude = self.baselines[fault_svc] * rng.uniform(5, 20)

            single_obs = self.generate_observational_data(
                n_samples=1,
                random_state=random_state + i + n_normal,
                inject_fault={fault_svc: fault_magnitude},
            )
            single_obs["is_incident"] = 1
            for svc in fault_services:
                single_obs[f"{svc}_degraded"] = 1 if svc == fault_svc else 0

            incident_frames.append(single_obs)

        incident_data = pd.concat(incident_frames, ignore_index=True)

        # Combine and shuffle
        combined = pd.concat([normal_data, incident_data], ignore_index=True)
        combined = combined.sample(frac=1, random_state=random_state).reset_index(drop=True)

        # Compute a system health score (outcome variable):
        # Lower is worse.  Based on gateway latency (the user-facing metric)
        # normalized to 0-100 scale.
        gateway_baseline = self.baselines["gateway"]
        combined["system_health"] = np.clip(
            100 - ((combined["gateway"] - gateway_baseline) / gateway_baseline) * 50,
            0, 100
        )

        logger.info(
            "Generated incident dataset: %d samples (%d normal, %d incidents)",
            len(combined), n_normal, n_incidents
        )
        return combined

    # ── DoWhy Integration ──────────────────────────────────────────────

    def build_dowhy_graph(
        self,
        treatment: Optional[str] = None,
        outcome: Optional[str] = None,
    ) -> str:
        """
        Export the causal DAG in GML format for DoWhy.

        DoWhy accepts the causal graph as a GML (Graph Modelling Language)
        string.  This converts our NetworkX DAG into that format, using
        sanitized node names (DoWhy/GML doesn't like hyphens in names).

        When treatment and outcome are provided (e.g., "redis_degraded"
        and "system_health"), they are added as explicit nodes in the
        graph with edges reflecting their causal relationships:
        - A treatment like "redis_degraded" is a parent of the
          corresponding service node (redis degradation causes redis
          latency to spike).
        - An outcome like "system_health" is a child of gateway
          (gateway latency determines user-facing system health).

        Parameters
        ----------
        treatment : str, optional
            Treatment variable to add as a node.
        outcome : str, optional
            Outcome variable to add as a node.

        Returns
        -------
        str
            GML-formatted graph string.
        """
        # DoWhy needs sanitized names (no hyphens)
        sanitized = nx.DiGraph()
        name_map = {svc: svc.replace("-", "_") for svc in self.services}

        for svc in self.services:
            sanitized.add_node(name_map[svc])

        for src, tgt in self.edges:
            sanitized.add_edge(name_map[src], name_map[tgt])

        # Add treatment node if specified and not already in graph.
        # E.g., "redis_degraded" → affects "redis" (the service).
        if treatment and treatment not in sanitized:
            sanitized.add_node(treatment)
            # Infer which service the treatment refers to.
            # Convention: "<service_sanitized>_degraded"
            for svc_raw in self.services:
                svc_san = svc_raw.replace("-", "_")
                if treatment == f"{svc_san}_degraded":
                    sanitized.add_edge(treatment, svc_san)
                    break

        # Add outcome node if specified and not already in graph.
        # E.g., "system_health" ← caused by "gateway" latency.
        if outcome and outcome not in sanitized:
            sanitized.add_node(outcome)
            gateway_san = "gateway"
            if gateway_san in sanitized:
                sanitized.add_edge(gateway_san, outcome)

        # Convert to GML string
        gml_lines = ["graph [directed 1"]
        for node in sanitized.nodes():
            gml_lines.append(f'  node [id "{node}" label "{node}"]')
        for src, tgt in sanitized.edges():
            gml_lines.append(f'  edge [source "{src}" target "{tgt}"]')
        gml_lines.append("]")
        return "\n".join(gml_lines)

    def create_dowhy_model(
        self,
        data: pd.DataFrame,
        treatment: str,
        outcome: str,
    ) -> "CausalModel":
        """
        Create a DoWhy CausalModel for causal inference.

        Parameters
        ----------
        data : pd.DataFrame
            Observational data with columns matching service names
            (hyphens replaced with underscores).
        treatment : str
            The treatment variable (e.g., "redis_degraded").
        outcome : str
            The outcome variable (e.g., "system_health").

        Returns
        -------
        dowhy.CausalModel
            A configured CausalModel ready for identification and
            estimation.

        Raises
        ------
        ImportError
            If dowhy is not installed.
        """
        if not DOWHY_AVAILABLE:
            raise ImportError(
                "DoWhy is not installed. Run: pip install dowhy\n"
                "This is required for causal inference in Milestone 3.B."
            )

        # Sanitize column names in data (replace hyphens with underscores)
        data_sanitized = data.copy()
        data_sanitized.columns = [c.replace("-", "_") for c in data_sanitized.columns]

        gml_graph = self.build_dowhy_graph(treatment=treatment, outcome=outcome)

        model = CausalModel(
            data=data_sanitized,
            treatment=treatment,
            outcome=outcome,
            graph=gml_graph,
        )

        logger.info(
            "Created DoWhy CausalModel: treatment=%s, outcome=%s, "
            "%d observations",
            treatment, outcome, len(data)
        )
        return model

    def identify_and_estimate(
        self,
        data: pd.DataFrame,
        treatment: str,
        outcome: str,
        method_name: str = "backdoor.linear_regression",
    ) -> Dict[str, Any]:
        """
        Full causal inference pipeline: identify → estimate → refute.

        This answers the causal question: "What is the causal effect of
        <treatment> on <outcome>?"

        For incident response, a typical question is:
        "What is the causal effect of Redis degradation on system health?"

        Parameters
        ----------
        data : pd.DataFrame
            Observational data.
        treatment : str
            Treatment variable name (sanitized, underscores).
        outcome : str
            Outcome variable name (sanitized, underscores).
        method_name : str
            DoWhy estimation method.  Options include:
            - "backdoor.linear_regression" (fast, interpretable)
            - "backdoor.propensity_score_matching" (non-parametric)
            - "iv.instrumental_variable" (when confounding is suspected)

        Returns
        -------
        dict
            Contains: causal_effect, confidence_interval,
            refutation_results, interpretation.
        """
        model = self.create_dowhy_model(data, treatment, outcome)

        # Step 1: Identification — find the estimand
        # DoWhy uses the causal graph to determine WHICH statistical
        # quantity corresponds to the causal effect (e.g., adjusting
        # for confounders via the backdoor criterion).
        identified_estimand = model.identify_effect(proceed_when_unidentifiable=True)
        logger.info("Identified estimand: %s", identified_estimand)

        # Step 2: Estimation — compute the causal effect
        estimate = model.estimate_effect(
            identified_estimand,
            method_name=method_name,
        )
        logger.info(
            "Estimated causal effect of %s on %s: %.4f",
            treatment, outcome, estimate.value
        )

        # Step 3: Refutation — how robust is this estimate?
        # Random common cause: add a random confounder and check if
        # the estimate changes significantly.  If it does, the
        # original estimate might be spurious.
        refutation_results = []
        try:
            refute_random = model.refute_estimate(
                identified_estimand,
                estimate,
                method_name="random_common_cause",
            )
            refutation_results.append({
                "method": "random_common_cause",
                "new_effect": float(refute_random.new_effect),
                "refutation_result": str(refute_random.refutation_result) if hasattr(refute_random, 'refutation_result') else "completed",
            })
            logger.info("Refutation (random common cause): %s", refute_random)
        except Exception as e:
            logger.warning("Refutation (random common cause) failed: %s", e)
            refutation_results.append({
                "method": "random_common_cause",
                "error": str(e),
            })

        try:
            refute_placebo = model.refute_estimate(
                identified_estimand,
                estimate,
                method_name="placebo_treatment_refuter",
                placebo_type="permute",
            )
            refutation_results.append({
                "method": "placebo_treatment",
                "new_effect": float(refute_placebo.new_effect),
                "refutation_result": str(refute_placebo.refutation_result) if hasattr(refute_placebo, 'refutation_result') else "completed",
            })
            logger.info("Refutation (placebo treatment): %s", refute_placebo)
        except Exception as e:
            logger.warning("Refutation (placebo treatment) failed: %s", e)
            refutation_results.append({
                "method": "placebo_treatment",
                "error": str(e),
            })

        # Interpretation
        causal_effect = float(estimate.value)
        if abs(causal_effect) < 1.0:
            strength = "negligible"
        elif abs(causal_effect) < 5.0:
            strength = "weak"
        elif abs(causal_effect) < 15.0:
            strength = "moderate"
        else:
            strength = "strong"

        direction = "negative" if causal_effect < 0 else "positive"

        return {
            "treatment": treatment,
            "outcome": outcome,
            "causal_effect": causal_effect,
            "effect_strength": strength,
            "effect_direction": direction,
            "method": method_name,
            "estimand": str(identified_estimand),
            "refutations": refutation_results,
            "interpretation": (
                f"A unit increase in '{treatment}' causes a {causal_effect:.2f} "
                f"unit change in '{outcome}'.  Effect strength: {strength} "
                f"({direction})."
            ),
        }

    # ── Visualization ──────────────────────────────────────────────────

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the SCM to a JSON-friendly dict."""
        return {
            "services": self.services,
            "edges": [{"cause": src, "effect": tgt} for src, tgt in self.edges],
            "baselines": self.baselines,
            "coefficients": {
                f"{src} → {tgt}": coeff
                for (src, tgt), coeff in self.coefficients.items()
            },
            "topological_order": self._topo_order,
            "dag_info": {
                "n_nodes": self._dag.number_of_nodes(),
                "n_edges": self._dag.number_of_edges(),
                "root_causes": [
                    n for n in self._dag.nodes()
                    if self._dag.in_degree(n) == 0
                ],
                "leaf_effects": [
                    n for n in self._dag.nodes()
                    if self._dag.out_degree(n) == 0
                ],
            },
        }

    def describe(self) -> str:
        """Human-readable description of the SCM."""
        lines = [
            "=" * 70,
            "STRUCTURAL CAUSAL MODEL — Incident Commander",
            "=" * 70,
            "",
            f"Services ({len(self.services)}):",
        ]
        for svc in self._topo_order:
            parents = self.get_parents(svc)
            children = self.get_children(svc)
            parent_str = ", ".join(parents) if parents else "(root cause)"
            children_str = ", ".join(children) if children else "(leaf effect)"
            lines.append(
                f"  {svc:<30s}  ← {parent_str:<40s}  → {children_str}"
            )

        lines.extend([
            "",
            f"Causal Edges ({len(self.edges)}):",
        ])
        for src, tgt in self.edges:
            coeff = self.coefficients.get((src, tgt), 0.0)
            lines.append(f"  {src} → {tgt}  (coefficient: {coeff:.2f})")

        lines.extend([
            "",
            f"Root causes (no parents): {[n for n in self._dag.nodes() if self._dag.in_degree(n) == 0]}",
            f"Leaf effects (no children): {[n for n in self._dag.nodes() if self._dag.out_degree(n) == 0]}",
            "=" * 70,
        ])
        return "\n".join(lines)


# ── Module-level convenience ───────────────────────────────────────────────

def build_default_scm() -> StructuralCausalModel:
    """
    Build the default SCM for the Incident Commander architecture.

    Returns the standard SCM with all services, edges, and coefficients
    matching the live system's topology.
    """
    return StructuralCausalModel()


def build_scm_from_graph(graph_snapshot: Dict[str, Any]) -> StructuralCausalModel:
    """
    Build an SCM from a live dependency graph snapshot.

    This connects the causal model to the REAL topology discovered by
    the Dependency Graph Builder, rather than using hardcoded edges.
    Causal coefficients default to 0.5 for auto-discovered edges.

    Parameters
    ----------
    graph_snapshot : dict
        Output of DependencyGraphBuilder.snapshot() or the /graph API:
        {"nodes": [{"id": "gateway"}, ...],
         "edges": [{"source": "gateway", "target": "auth-service", ...}, ...]}

    Returns
    -------
    StructuralCausalModel
        SCM with edges from the live graph.
    """
    services = [node["id"] for node in graph_snapshot.get("nodes", [])]
    edges = [
        (edge["source"], edge["target"])
        for edge in graph_snapshot.get("edges", [])
    ]

    # Check if the resulting graph is a DAG; if not, break cycles by
    # removing edges with the lowest call counts.
    g = nx.DiGraph(edges)
    while not nx.is_directed_acyclic_graph(g):
        # Find a cycle and remove the weakest edge in it
        cycle = nx.find_cycle(g)
        # Remove the last edge in the cycle (arbitrary but deterministic)
        g.remove_edge(*cycle[-1])
        edges = list(g.edges())
        logger.warning(
            "Removed edge %s → %s to break cycle in causal graph",
            cycle[-1][0], cycle[-1][1]
        )

    # Default coefficients for auto-discovered edges
    coefficients = {}
    for src, tgt in edges:
        # Use known coefficient if available, else default to 0.5
        coefficients[(src, tgt)] = CAUSAL_COEFFICIENTS.get((src, tgt), 0.5)

    return StructuralCausalModel(
        services=services,
        edges=edges,
        coefficients=coefficients,
    )


# ── Main ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 3.6 — Structural Causal Model")
    print("=" * 70)

    # 1. Build the default SCM
    scm = build_default_scm()
    print(scm.describe())

    # 2. Generate observational data
    print("\n📊 Generating observational data (1000 samples)...")
    data = scm.generate_observational_data(n_samples=1000)
    print(data.describe().to_string())

    # 3. Generate incident dataset
    print("\n🔥 Generating incident dataset (700 normal + 300 incidents)...")
    incident_data = scm.generate_incident_dataset(
        n_normal=700, n_incidents=300
    )
    print(f"   Columns: {list(incident_data.columns)}")
    print(f"   Shape:   {incident_data.shape}")
    print(f"   Incidents: {incident_data['is_incident'].sum()}")

    # 4. Run causal inference with DoWhy (if available)
    if DOWHY_AVAILABLE:
        print("\n🔬 Running causal inference with DoWhy...")
        print("   Question: 'What is the causal effect of Redis degradation")
        print("              on system health?'")

        result = scm.identify_and_estimate(
            data=incident_data,
            treatment="redis_degraded",
            outcome="system_health",
            method_name="backdoor.linear_regression",
        )

        print(f"\n   Causal Effect:   {result['causal_effect']:.4f}")
        print(f"   Effect Strength: {result['effect_strength']}")
        print(f"   Interpretation:  {result['interpretation']}")

        print("\n   Refutation Results:")
        for ref in result["refutations"]:
            if "error" in ref:
                print(f"     {ref['method']}: FAILED ({ref['error']})")
            else:
                print(f"     {ref['method']}: new_effect={ref['new_effect']:.4f}")

        # Also test Postgres
        print("\n   Question: 'What is the causal effect of Postgres degradation")
        print("              on system health?'")

        result_pg = scm.identify_and_estimate(
            data=incident_data,
            treatment="postgres_degraded",
            outcome="system_health",
            method_name="backdoor.linear_regression",
        )
        print(f"\n   Causal Effect:   {result_pg['causal_effect']:.4f}")
        print(f"   Interpretation:  {result_pg['interpretation']}")
    else:
        print("\n⚠️  DoWhy not installed. Skipping causal inference.")
        print("   Run: pip install dowhy")

    # 5. Show the DAG info
    print("\n📈 SCM Summary:")
    info = scm.to_dict()
    print(f"   Root causes: {info['dag_info']['root_causes']}")
    print(f"   Leaf effects: {info['dag_info']['leaf_effects']}")
    print(f"   Causal paths from redis → gateway:")

    for path in nx.all_simple_paths(scm.dag, "redis", "gateway"):
        print(f"     {' → '.join(path)}")

    print("\n✅ Step 3.6 complete!")
    print("\nNext: Step 3.7 — Run counterfactual queries with DoWhy/EconML")

