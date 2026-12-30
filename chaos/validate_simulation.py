"""
Validate Simulation — Milestone 2.F (Step 2.11)
=================================================
Validates the blast-radius simulation engine by:
  1. Running a simulation via the API to get predicted impact
  2. Triggering a REAL fault injection (kill_pod.py)
  3. Observing the actual impact from the dependency graph
  4. Comparing predicted vs. actual and computing accuracy metrics

This is MODEL VALIDATION — the core of the scientific method applied to
infrastructure reasoning. A simulator that can't predict reality is just
a toy. This script closes the loop and gives us a quantitative measure
of how well our cascade model matches what actually happens.

Why this matters:
-----------------
- Builds trust in the simulation: "we validated it against 50 real failures"
- Identifies blind spots: services the model underestimates or overestimates
- Tracks accuracy over time: does the model degrade as the system evolves?
- Enables iterative improvement: Stage 4's ML models will be trained on
  this validation data

Learning Objective:
  Model validation methodology — predicted vs. actual.

Usage:
    python validate_simulation.py                           # validate one random service
    python validate_simulation.py --service payment-service  # validate specific service
    python validate_simulation.py --runs 10                 # run 10 validation rounds
    python validate_simulation.py --save results.json       # save validation data
"""

import argparse
import asyncio
import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

import httpx
from dotenv import load_dotenv

load_dotenv()

# ── Configuration ──────────────────────────────────────────────────────────

SIMULATION_ENGINE_URL = "http://localhost:8009"
DEPENDENCY_GRAPH_URL = "http://localhost:8006"
API_KEY = "test-key-123"  # Should match .env
AUTH_HEADERS = {"X-API-Key": API_KEY}

# How long to wait after killing a pod before measuring actual impact
OBSERVATION_WINDOW_SECONDS = 30

# Services that are safe to kill for validation
SAFE_VALIDATION_TARGETS = [
    "inventory-service",
    "auth-service",
    "payment-service",
    "recommendation-service",
    "notification-service",
]


# ── Data Models ────────────────────────────────────────────────────────────

@dataclass
class PredictedImpact:
    """What the simulation predicted would happen."""
    failed_service: str
    affected_services: list[str]
    total_affected: int
    max_depth: int
    strategy: str
    simulated_at: str


@dataclass
class ActualImpact:
    """What actually happened in the real system."""
    failed_service: str
    affected_services: list[str]  # Services with increased errors/latency
    total_affected: int
    observed_at: str
    observation_window_seconds: int


@dataclass
class ValidationResult:
    """Comparison between predicted and actual."""
    failed_service: str
    predicted_count: int
    actual_count: int
    predicted_services: list[str]
    actual_services: list[str]
    true_positives: list[str]  # Correctly predicted as affected
    false_positives: list[str]  # Predicted affected but weren't
    false_negatives: list[str]  # Actually affected but not predicted
    precision: float  # TP / (TP + FP)
    recall: float     # TP / (TP + FN)
    f1_score: float   # Harmonic mean of precision and recall
    accuracy: float   # (TP + TN) / Total (rough proxy)
    timestamp: str


# ── API Interactions ───────────────────────────────────────────────────────

async def run_simulation(service: str) -> PredictedImpact:
    """
    Call the simulation engine to predict blast radius.
    """
    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{SIMULATION_ENGINE_URL}/simulate/fail/{service}",
            headers={**AUTH_HEADERS, "Content-Type": "application/json"},
            json={"strategy": "bfs", "max_depth": None},
            timeout=30.0,
        )
        response.raise_for_status()
        data = response.json()

        return PredictedImpact(
            failed_service=data["failed_service"],
            affected_services=[svc["service_name"] for svc in data["affected_services"]],
            total_affected=data["total_affected"],
            max_depth=data["max_depth_reached"],
            strategy=data["strategy"],
            simulated_at=data["simulated_at"],
        )


async def get_current_graph_state() -> dict:
    """
    Fetch the current dependency graph to establish baseline.
    """
    async with httpx.AsyncClient() as client:
        response = await client.get(
            f"{DEPENDENCY_GRAPH_URL}/graph",
            headers=AUTH_HEADERS,
            timeout=10.0,
        )
        response.raise_for_status()
        return response.json()


# ── Fault Injection ────────────────────────────────────────────────────────

def kill_pod_for_service(service: str, namespace: str = "default") -> str:
    """
    Kill a pod from the specified service using kill_pod.py.
    Returns the name of the killed pod.
    """
    print(f"[FAULT] Triggering fault injection: killing pod from {service}...")

    # Run kill_pod.py with --service flag
    try:
        result = subprocess.run(
            ["python", "kill_pod.py", "--service", service, "--namespace", namespace],
            capture_output=True,
            text=True,
            check=True,
        )
        print(result.stdout)
        # Extract pod name from output
        for line in result.stdout.split('\n'):
            if "Killing Pod" in line:
                # Line format: "Killing Pod 'pod-name-xxx' (service: ..."
                pod_name = line.split("'")[1]
                return pod_name
        return "unknown"
    except subprocess.CalledProcessError as exc:
        print(f"[ERROR] Fault injection failed: {exc.stderr}", file=sys.stderr)
        sys.exit(1)
    except FileNotFoundError:
        print("[ERROR] kill_pod.py not found in current directory", file=sys.stderr)
        sys.exit(1)


# ── Impact Observation ─────────────────────────────────────────────────────

async def observe_actual_impact(
    failed_service: str,
    baseline_graph: dict,
    wait_seconds: int,
) -> ActualImpact:
    """
    Observe the actual impact after fault injection.

    In a production system, we'd query metrics (error rate spikes, latency
    increases) from Prometheus. For now, we approximate by checking which
    services' call counts DROP (because they lost a dependency).

    This is a simplified heuristic — Stage 3 will add metrics-based detection.
    """
    print(f"[WAIT] Waiting {wait_seconds} seconds to observe impact...")
    await asyncio.sleep(wait_seconds)

    print("[QUERY] Querying post-failure graph state...")
    post_failure_graph = await get_current_graph_state()

    # Build edge maps
    baseline_edges = {
        (e["source"], e["target"]): e.get("call_count", 0)
        for e in baseline_graph.get("edges", [])
    }
    post_failure_edges = {
        (e["source"], e["target"]): e.get("call_count", 0)
        for e in post_failure_graph.get("edges", [])
    }

    # Detect services with significant call count drops or complete edge loss
    affected = set([failed_service])

    for (src, tgt), baseline_count in baseline_edges.items():
        post_count = post_failure_edges.get((src, tgt), 0)

        # If edge disappeared or call count dropped significantly
        if post_count < baseline_count * 0.5:  # 50% drop threshold
            # Both source and target are affected
            affected.add(src)
            affected.add(tgt)

    # Also check for services that have edges TO the failed service
    # (they would be impacted immediately)
    for (src, tgt) in baseline_edges:
        if tgt == failed_service:
            affected.add(src)
        if src == failed_service:
            affected.add(tgt)

    affected_list = sorted(affected)

    return ActualImpact(
        failed_service=failed_service,
        affected_services=affected_list,
        total_affected=len(affected_list),
        observed_at=datetime.now(timezone.utc).isoformat(),
        observation_window_seconds=wait_seconds,
    )


# ── Validation Metrics ─────────────────────────────────────────────────────

def compute_validation_metrics(
    predicted: PredictedImpact,
    actual: ActualImpact,
    total_services: int,
) -> ValidationResult:
    """
    Compute precision, recall, F1, and accuracy by comparing predicted vs actual.
    """
    predicted_set = set(predicted.affected_services)
    actual_set = set(actual.affected_services)

    # Confusion matrix components
    true_positives = predicted_set & actual_set
    false_positives = predicted_set - actual_set
    false_negatives = actual_set - predicted_set
    # True negatives: services NOT predicted and NOT affected
    # (total_services - union of predicted and actual)
    true_negatives_count = total_services - len(predicted_set | actual_set)

    tp_count = len(true_positives)
    fp_count = len(false_positives)
    fn_count = len(false_negatives)

    # Metrics
    precision = tp_count / (tp_count + fp_count) if (tp_count + fp_count) > 0 else 0.0
    recall = tp_count / (tp_count + fn_count) if (tp_count + fn_count) > 0 else 0.0
    f1 = (2 * precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0

    # Accuracy: (TP + TN) / Total
    accuracy = (tp_count + true_negatives_count) / total_services if total_services > 0 else 0.0

    return ValidationResult(
        failed_service=predicted.failed_service,
        predicted_count=predicted.total_affected,
        actual_count=actual.total_affected,
        predicted_services=predicted.affected_services,
        actual_services=actual.affected_services,
        true_positives=sorted(true_positives),
        false_positives=sorted(false_positives),
        false_negatives=sorted(false_negatives),
        precision=precision,
        recall=recall,
        f1_score=f1,
        accuracy=accuracy,
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


# ── Main Validation Flow ───────────────────────────────────────────────────

async def validate_one_service(service: str, namespace: str) -> ValidationResult:
    """
    Run one full validation cycle for a service.
    """
    print(f"\n{'='*70}")
    print(f"VALIDATION RUN: {service}")
    print(f"{'='*70}\n")

    # Step 1: Get baseline graph state
    print("[BASELINE] Capturing baseline graph state...")
    baseline_graph = await get_current_graph_state()
    total_services = len(baseline_graph.get("nodes", []))
    print(f"   Total services in graph: {total_services}")

    # Step 2: Run simulation to get prediction
    print(f"\n[SIMULATE] Running simulation for {service}...")
    predicted = await run_simulation(service)
    print(f"   Predicted {predicted.total_affected} services affected")
    print(f"   Predicted services: {', '.join(predicted.affected_services[:5])}{'...' if len(predicted.affected_services) > 5 else ''}")

    # Step 3: Trigger real fault
    print(f"\n[INJECT] Triggering REAL fault injection...")
    killed_pod = kill_pod_for_service(service, namespace)
    print(f"   Killed pod: {killed_pod}")

    # Step 4: Observe actual impact
    print(f"\n[OBSERVE] Observing actual impact...")
    actual = await observe_actual_impact(
        failed_service=service,
        baseline_graph=baseline_graph,
        wait_seconds=OBSERVATION_WINDOW_SECONDS,
    )
    print(f"   Actually affected {actual.total_affected} services")
    print(f"   Actual services: {', '.join(actual.affected_services[:5])}{'...' if len(actual.affected_services) > 5 else ''}")

    # Step 5: Compute validation metrics
    print(f"\n[METRICS] Computing validation metrics...")
    result = compute_validation_metrics(predicted, actual, total_services)

    print(f"\n{'='*70}")
    print(f"VALIDATION RESULTS")
    print(f"{'='*70}")
    print(f"Service:              {result.failed_service}")
    print(f"Predicted affected:   {result.predicted_count}")
    print(f"Actually affected:    {result.actual_count}")
    print(f"\nConfusion Matrix:")
    print(f"  True Positives:     {len(result.true_positives)} — {result.true_positives[:3]}{'...' if len(result.true_positives) > 3 else ''}")
    print(f"  False Positives:    {len(result.false_positives)} — {result.false_positives[:3]}{'...' if len(result.false_positives) > 3 else ''}")
    print(f"  False Negatives:    {len(result.false_negatives)} — {result.false_negatives[:3]}{'...' if len(result.false_negatives) > 3 else ''}")
    print(f"\nMetrics:")
    print(f"  Precision:          {result.precision:.2%}")
    print(f"  Recall:             {result.recall:.2%}")
    print(f"  F1 Score:           {result.f1_score:.2%}")
    print(f"  Accuracy:           {result.accuracy:.2%}")
    print(f"{'='*70}\n")

    return result


async def validate_multiple(
    services: list[str],
    namespace: str,
    delay_between_runs: int = 60,
) -> list[ValidationResult]:
    """
    Run validation across multiple services with delay between runs.
    """
    results = []

    for i, service in enumerate(services):
        result = await validate_one_service(service, namespace)
        results.append(result)

        # Delay between runs to let system stabilize (except after last run)
        if i < len(services) - 1:
            print(f"[PAUSE] Waiting {delay_between_runs}s for system to stabilize before next run...")
            await asyncio.sleep(delay_between_runs)

    return results


def print_aggregate_metrics(results: list[ValidationResult]) -> None:
    """Print aggregate statistics across all validation runs."""
    if not results:
        return

    print(f"\n{'='*70}")
    print(f"AGGREGATE VALIDATION METRICS ({len(results)} runs)")
    print(f"{'='*70}")

    avg_precision = sum(r.precision for r in results) / len(results)
    avg_recall = sum(r.recall for r in results) / len(results)
    avg_f1 = sum(r.f1_score for r in results) / len(results)
    avg_accuracy = sum(r.accuracy for r in results) / len(results)

    print(f"Average Precision:   {avg_precision:.2%}")
    print(f"Average Recall:      {avg_recall:.2%}")
    print(f"Average F1 Score:    {avg_f1:.2%}")
    print(f"Average Accuracy:    {avg_accuracy:.2%}")

    # Best and worst
    best = max(results, key=lambda r: r.f1_score)
    worst = min(results, key=lambda r: r.f1_score)

    print(f"\nBest F1 Score:       {best.f1_score:.2%} ({best.failed_service})")
    print(f"Worst F1 Score:      {worst.f1_score:.2%} ({worst.failed_service})")
    print(f"{'='*70}\n")


def save_results(results: list[ValidationResult], filepath: str) -> None:
    """Save validation results to JSON file."""
    data = {
        "validation_run_at": datetime.now(timezone.utc).isoformat(),
        "total_validations": len(results),
        "results": [asdict(r) for r in results],
    }

    Path(filepath).write_text(json.dumps(data, indent=2))
    print(f"[SAVED] Validation results saved to {filepath}")


# ── CLI ────────────────────────────────────────────────────────────────────

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate blast-radius simulation against real fault injection."
    )
    parser.add_argument(
        "--service",
        default=None,
        help="Validate a specific service (default: random from safe list)",
    )
    parser.add_argument(
        "--runs",
        type=int,
        default=1,
        help="Number of validation runs (default: 1)",
    )
    parser.add_argument(
        "--namespace",
        default="default",
        help="Kubernetes namespace (default: default)",
    )
    parser.add_argument(
        "--save",
        default=None,
        help="Save validation results to JSON file",
    )
    parser.add_argument(
        "--delay",
        type=int,
        default=60,
        help="Seconds to wait between validation runs (default: 60)",
    )

    args = parser.parse_args()

    # Build service list
    if args.service:
        services = [args.service]
    else:
        import random
        services = random.sample(SAFE_VALIDATION_TARGETS, min(args.runs, len(SAFE_VALIDATION_TARGETS)))

    # Run validation
    results = asyncio.run(validate_multiple(services, args.namespace, args.delay))

    # Print aggregate metrics if multiple runs
    if len(results) > 1:
        print_aggregate_metrics(results)

    # Save results if requested
    if args.save:
        save_results(results, args.save)

    # Exit with non-zero if average F1 is below threshold
    avg_f1 = sum(r.f1_score for r in results) / len(results) if results else 0
    if avg_f1 < 0.6:
        print(f"[WARNING] Average F1 score ({avg_f1:.2%}) is below 60% threshold")
        sys.exit(1)

    print("[SUCCESS] Validation complete!")


if __name__ == "__main__":
    main()
