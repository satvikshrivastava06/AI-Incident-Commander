"""
Feature Engineering for ML-Based Root Cause Analysis (Step 3.1)
==============================================================
Converts raw telemetry, graph state, and deployment data into a
structured feature vector for supervised learning models.

Feature Vector Design:
----------------------
For each implicated service, we build a vector:
1. Telemetry Features (Normalized):
   - CPU Usage (z-score or % change from baseline)
   - Memory Usage (z-score or % change from baseline)
   - P95 Latency (z-score or % change from baseline)
   - Error Rate (binary or % increase)
2. Graph Features:
   - Dependency Distance (hops from the original detected anomaly)
   - Betweenness Centrality (how critical is this node in the overall flow?)
   - In-degree / Out-degree (how many services depend on it / how many does it call?)
3. Temporal/Deployment Features:
   - Time since last deployment (seconds)
   - Deployment happened within window (binary)
4. Contextual Features:
   - Service role (gateway, auth, payment, etc. - one-hot encoded)

Learning Objective:
  Feature engineering; joining telemetry + graph + deployment data.
"""

from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

# --- Constants ---
DEPLOYMENT_WINDOW_SECONDS = 3600  # 1 hour window for deployment correlation

class FeatureExtractor:
    def __init__(self, telemetry_provider, graph_provider, deployment_provider):
        """
        Args:
            telemetry_provider: Object providing access to Prometheus/Loki metrics.
            graph_provider: Object providing access to Neo4j/NetworkX graph.
            deployment_provider: Object providing access to the Incident Engine's deployment table.
        """
        self.telemetry = telemetry_provider
        self.graph = graph_provider
        self.deployments = deployment_provider

    async def extract_features_for_incident(self, incident_id: str, service_name: str, timestamp: datetime) -> Dict[str, float]:
        """
        Builds a feature vector for a specific service implicated in an incident.
        """
        # 1. Telemetry Features
        # In a real system, we'd query Prometheus for a window around the timestamp.
        # Here we simulate the retrieval of normalized metrics.
        metrics = await self.telemetry.get_metrics_for_service(service_name, timestamp)

        # 2. Graph Features
        graph_stats = await self.graph.get_service_stats(service_name)

        # 3. Deployment Features
        last_deploy = await self.deployments.get_last_deployment(service_name, timestamp)

        # Compute time since deployment
        time_since_deploy = float('inf')
        deploy_in_window = 0.0
        if last_deploy:
            delta = (timestamp - last_deploy.deployed_at).total_seconds()
            time_since_deploy = delta
            deploy_in_window = 1.0 if delta <= DEPLOYMENT_WINDOW_SECONDS else 0.0

        # Construct the final vector
        features = {
            # Telemetry
            "cpu_usage_delta": metrics.get("cpu_delta", 0.0),
            "mem_usage_delta": metrics.get("mem_delta", 0.0),
            "latency_p95_delta": metrics.get("latency_delta", 0.0),
            "error_rate_delta": metrics.get("error_delta", 0.0),

            # Graph
            "dependency_distance": graph_stats.get("distance", 0.0),
            "centrality": graph_stats.get("centrality", 0.0),
            "in_degree": float(graph_stats.get("in_degree", 0)),
            "out_degree": float(graph_stats.get("out_degree", 0)),

            # Temporal
            "time_since_deployment": time_since_deploy,
            "deployment_in_window": deploy_in_window,
        }

        return features

    def create_training_dataset(self, labeled_incidents: List[Dict[str, Any]]) -> pd.DataFrame:
        """
        Converts a list of labeled incidents into a pandas DataFrame for training.

        labeled_incidents: [
            {
                "incident_id": "...",
                "service_name": "...",
                "actual_root_cause": "payment-service",
                "timestamp": datetime(...)
            },
            ...
        ]
        """
        data = []
        for inc in labeled_incidents:
            # We would normally call extract_features_for_incident here
            # For training scripts, we often use pre-computed feature dumps.
            pass

        return pd.DataFrame(data)

# Mock providers for standalone testing/demonstration
class MockTelemetry:
    async def get_metrics_for_service(self, service, ts):
        return {"cpu_delta": 1.5, "mem_delta": 0.2, "latency_delta": 2.1, "error_delta": 0.8}

class MockGraph:
    async def get_service_stats(self, service):
        return {"distance": 1.0, "centrality": 0.45, "in_degree": 2, "out_degree": 1}

class MockDeployments:
    async def get_last_deployment(self, service, ts):
        from dataclasses import dataclass
        @dataclass
        class Deployment:
            deployed_at: datetime
        return Deployment(deployed_at=datetime.now(timezone.utc))

if __name__ == "__main__":
    import asyncio

    async def test():
        extractor = FeatureExtractor(MockTelemetry(), MockGraph(), MockDeployments())
        features = await extractor.extract_features_for_incident(
            "inc-123", "payment-service", datetime.now(timezone.utc)
        )
        print(f"Extracted Features: {features}")

    asyncio.run(test())
