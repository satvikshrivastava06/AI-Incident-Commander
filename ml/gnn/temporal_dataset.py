"""
Temporal Graph Dataset for Temporal GNNs — Step 4.4
====================================================
Builds time-windowed graph snapshots for training Temporal Graph Networks
(TGN) or other temporal GNN architectures.

This extends the static graph dataset (Step 4.1) to include a TEMPORAL
dimension: we track how the graph structure AND node features evolve over
time, enabling the model to predict "which service fails NEXT" based on
the sequence of prior states.

Why Temporal GNNs?
------------------
Static GNNs (GraphSAGE, GAT) see one graph snapshot. They answer:
"Given the CURRENT graph state, which service is the root cause?"

Temporal GNNs see a SEQUENCE of graph snapshots. They answer:
"Given the HISTORY of graph states, which service will fail NEXT?"

This enables PREDICTIVE failure propagation — not just root cause
diagnosis after the fact, but forecasting where the failure will spread.

Architecture Options:
---------------------
1. TGN (Temporal Graph Networks) — Uses memory modules to maintain
   node states over time, updated via message passing when edges
   appear. Best for continuous-time dynamic graphs.

2. DySAT (Dynamic Self-Attention) — Uses structural and temporal
   self-attention over graph snapshots.

3. EvolveGCN — Evolves GCN weights over time using RNNs.

4. Rolling Window GNN — Simpler: feed a sequence of static graph
   snapshots into an LSTM/Transformer. Good baseline.

We'll implement Option 4 (Rolling Window) as it's the simplest
to understand and integrate, then show how to extend to TGN.

Learning Objective:
  Representing time as a sequence of graph states; combining temporal
  + graph structure; predictive failure propagation.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx
import networkx as nx
import numpy as np
import torch
from torch_geometric.data import Data, TemporalData

try:
    import neo4j
    from neo4j import GraphDatabase
    NEO4J_AVAILABLE = True
except ImportError:
    NEO4J_AVAILABLE = False

from dotenv import load_dotenv
from graph_dataset import GraphDatasetBuilder, IncidentGraphSample, FEATURE_NAMES, SERVICE_ROLES

load_dotenv()

logger = logging.getLogger("gnn-temporal-dataset")

# ── Configuration ────────────────────────────────────────────────────────────

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USER = os.getenv("NEO4J_USER", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "incident_commander")

INCIDENT_ENGINE_URL = os.getenv("INCIDENT_ENGINE_URL", "http://localhost:8007")
API_KEY = os.getenv("API_KEY", "")

PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")

# Temporal configuration
SNAPSHOT_INTERVAL_MINUTES = 5  # How often to snapshot the graph
HISTORY_WINDOW_HOURS = 2       # How far back to look
NUM_SNAPSHOTS = int(HISTORY_WINDOW_HOURS * 60 / SNAPSHOT_INTERVAL_MINUTES)  # 24 snapshots


@dataclass
class TemporalGraphSnapshot:
    """
    A single graph snapshot at a specific timestamp.
    """
    timestamp: datetime
    service_names: List[str]
    edge_index: torch.Tensor  # [2, E]
    node_features: torch.Tensor  # [N, F]
    # Optional: edge features, edge timestamps
    edge_attr: Optional[torch.Tensor] = None


@dataclass
class TemporalTrainingSample:
    """
    A training sample for temporal GNN: a sequence of snapshots
    leading up to a failure event.
    """
    incident_id: str
    failure_time: datetime
    root_cause_service: str
    root_cause_idx: int
    snapshots: List[TemporalGraphSnapshot]  # Length = NUM_SNAPSHOTS
    # Target: which service fails next (at failure_time)?
    target_service_idx: int


class TemporalGraphDatasetBuilder(GraphDatasetBuilder):
    """
    Extends GraphDatasetBuilder to create temporal sequences.

    Instead of one graph per incident, we build a SEQUENCE of graphs
    showing how the system state evolved before the incident.
    """

    def __init__(
        self,
        neo4j_uri: str = NEO4J_URI,
        neo4j_user: str = NEO4J_USER,
        neo4j_password: str = NEO4J_PASSWORD,
        incident_engine_url: str = INCIDENT_ENGINE_URL,
        prometheus_url: str = PROMETHEUS_URL,
        api_key: str = API_KEY,
        snapshot_interval_minutes: int = SNAPSHOT_INTERVAL_MINUTES,
        history_window_hours: int = HISTORY_WINDOW_HOURS,
    ):
        super().__init__(
            neo4j_uri=neo4j_uri,
            neo4j_user=neo4j_user,
            neo4j_password=neo4j_password,
            incident_engine_url=incident_engine_url,
            prometheus_url=prometheus_url,
            api_key=api_key,
        )
        self.snapshot_interval = timedelta(minutes=snapshot_interval_minutes)
        self.history_window = timedelta(hours=history_window_hours)
        self.num_snapshots = int(history_window_hours * 60 / snapshot_interval_minutes)

    # ── Temporal Graph Construction ──────────────────────────────────────────

    async def build_temporal_snapshots(
        self,
        service_names: List[str],
        name_to_idx: Dict[str, int],
        end_time: datetime,
    ) -> List[TemporalGraphSnapshot]:
        """
        Build a sequence of graph snapshots going backwards from end_time.

        For each snapshot time:
        1. Get graph topology at that time (from Neo4j - current as proxy)
        2. Get node features at that time (from Prometheus)
        3. Combine into TemporalGraphSnapshot
        """
        snapshots = []

        # We need to go back in time: end_time, end_time - interval, ...
        for i in range(self.num_snapshots):
            snapshot_time = end_time - (self.snapshot_interval * i)

            # Fetch features at this historical time
            telemetry_features = await self.fetch_telemetry_features(
                service_names, snapshot_time, window_minutes=5
            )

            deploy_features = await self.fetch_deployment_features(
                service_names, snapshot_time
            )

            struct_features = self.compute_graph_structural_features(
                service_names, self._get_edges_from_names(service_names)
            )

            role_features = self.get_service_role_features(service_names)

            # Combine features
            all_features = np.hstack([
                telemetry_features,
                struct_features,
                deploy_features,
                role_features,
            ])

            # Normalize per feature
            for j in range(all_features.shape[1]):
                col = all_features[:, j]
                mean = col.mean()
                std = col.std()
                if std > 1e-6:
                    all_features[:, j] = (col - mean) / std

            # Get edge index (current topology as proxy for historical)
            # In a real system, we'd query Neo4j for edges at that timestamp
            edges = self._get_edges_from_names(service_names)
            edge_index = torch.tensor(edges, dtype=torch.long).t().contiguous() if edges else torch.empty((2, 0), dtype=torch.long)

            snapshot = TemporalGraphSnapshot(
                timestamp=snapshot_time,
                service_names=service_names,
                edge_index=edge_index,
                node_features=torch.tensor(all_features, dtype=torch.float),
            )
            snapshots.append(snapshot)

        # Reverse so snapshots[0] is oldest, snapshots[-1] is most recent
        snapshots.reverse()
        return snapshots

    def _get_edges_from_names(self, service_names: List[str]) -> List[Tuple[int, int]]:
        """Get edges from Neo4j (cached or fresh)."""
        # For simplicity, use current graph topology
        # In production, query Neo4j with timestamp filter
        _, edges, _ = self.fetch_dependency_graph()
        return edges

    # ── Incident-based Temporal Samples ──────────────────────────────────────

    async def build_temporal_samples(
        self,
        max_incidents: int = 100,
        since_days: int = 30,
    ) -> List[TemporalTrainingSample]:
        """
        Build temporal training samples from resolved incidents.

        For each incident, create a sequence of graph snapshots
        leading up to the failure time.
        """
        if not self.api_key:
            raise RuntimeError("API_KEY not set.")

        headers = {"X-API-Key": self.api_key}

        async with httpx.AsyncClient(timeout=30.0) as client:
            resp = await client.get(
                f"{self.incident_engine_url}/incidents",
                params={"status": "resolved", "limit": max_incidents},
                headers=headers,
            )
            resp.raise_for_status()
            incidents = resp.json()

        cutoff = datetime.now(timezone.utc).timestamp() - (since_days * 86400)
        incidents = [
            inc for inc in incidents
            if inc.get("resolved_at") and
            datetime.fromisoformat(inc["resolved_at"].replace("Z", "+00:00")).timestamp() >= cutoff
        ]
        incidents = [inc for inc in incidents if inc.get("confirmed_root_cause")]

        logger.info(f"Building temporal dataset from {len(incidents)} incidents")

        # Get current graph topology
        service_names, edges, name_to_idx = self.fetch_dependency_graph()

        samples = []

        for inc in incidents:
            try:
                incident_id = inc["id"]
                failure_time = datetime.fromisoformat(
                    inc["detected_at"].replace("Z", "+00:00")
                )
                root_cause = inc["confirmed_root_cause"]

                if root_cause not in name_to_idx:
                    continue

                root_cause_idx = name_to_idx[root_cause]

                # Build temporal snapshots
                snapshots = await self.build_temporal_snapshots(
                    service_names, name_to_idx, failure_time
                )

                # The target is the root cause at the failure time
                sample = TemporalTrainingSample(
                    incident_id=incident_id,
                    failure_time=failure_time,
                    root_cause_service=root_cause,
                    root_cause_idx=root_cause_idx,
                    snapshots=snapshots,
                    target_service_idx=root_cause_idx,
                )
                samples.append(sample)

            except Exception as e:
                logger.error(f"Failed to build temporal sample for {inc.get('id')}: {e}")

        logger.info(f"Built {len(samples)} temporal training samples")
        return samples

    def convert_to_pyg_temporal(
        self,
        samples: List[TemporalTrainingSample],
    ) -> Tuple[List[Data], torch.Tensor]:
        """
        Convert temporal samples to PyTorch Geometric format.

        Returns:
            - List of Data objects (one per snapshot per incident)
            - Target tensor [num_samples] with root cause indices
        """
        # Flatten: each sample becomes a sequence
        # For training, we can either:
        # 1. Use PyG's TemporalData (for TGN)
        # 2. Use a list of Data + sequence modeling (LSTM/Transformer)
        # We'll do option 2 for simplicity.

        sequences = []
        targets = []

        for sample in samples:
            seq = []
            for snapshot in sample.snapshots:
                data = Data(
                    x=snapshot.node_features,
                    edge_index=snapshot.edge_index,
                    # Add timestamp as a feature
                    timestamp=torch.full(
                        (snapshot.node_features.shape[0], 1),
                        snapshot.timestamp.timestamp(),
                        dtype=torch.float
                    ),
                )
                seq.append(data)
            sequences.append(seq)
            targets.append(sample.target_service_idx)

        return sequences, torch.tensor(targets, dtype=torch.long)


# ── TGN-specific Data Format (for PyTorch Geometric Temporal) ───────────────

def convert_to_tgn_format(
    samples: List[TemporalTrainingSample],
) -> TemporalData:
    """
    Convert temporal samples to PyG's TemporalData format for TGN training.

    TemporalData expects:
    - src: source nodes [num_events]
    - dst: destination nodes [num_events]
    - t: timestamps [num_events]
    - msg: edge features/messages [num_events, msg_dim]
    - y: labels (optional)

    For our use case, we treat each "snapshot" as a set of edges
    that are active at that timestamp.
    """
    all_src = []
    all_dst = []
    all_t = []
    all_msg = []
    all_y = []  # node-level labels at each timestamp

    for sample in samples:
        for snapshot in sample.snapshots:
            # Edges at this snapshot
            edge_index = snapshot.edge_index
            if edge_index.shape[1] > 0:
                all_src.append(edge_index[0])
                all_dst.append(edge_index[1])
                timestamps = torch.full(
                    (edge_index.shape[1],),
                    snapshot.timestamp.timestamp(),
                    dtype=torch.float
                )
                all_t.append(timestamps)

                # Edge features: could be call_count, avg_latency from telemetry
                # For now, use zeros
                msg_dim = 4  # call_count, avg_latency, latency_delta, error_delta
                all_msg.append(torch.zeros(edge_index.shape[1], msg_dim))

            # Node labels at this snapshot (only at final snapshot = failure time)
            # For TGN, we typically do link prediction or node classification
            # Here we want: at the LAST snapshot, predict which node fails
            if snapshot == sample.snapshots[-1]:
                # Final snapshot has the failure label
                y = torch.zeros(snapshot.node_features.shape[0], dtype=torch.long)
                y[sample.target_service_idx] = 1
                all_y.append(y)

    # Concatenate all events
    if all_src:
        src = torch.cat(all_src)
        dst = torch.cat(all_dst)
        t = torch.cat(all_t)
        msg = torch.cat(all_msg)
    else:
        src = torch.empty(0, dtype=torch.long)
        dst = torch.empty(0, dtype=torch.long)
        t = torch.empty(0, dtype=torch.float)
        msg = torch.empty(0, 4, dtype=torch.float)

    temporal_data = TemporalData(
        src=src,
        dst=dst,
        t=t,
        msg=msg,
    )

    # Add node labels as separate attribute
    if all_y:
        temporal_data.y = torch.cat(all_y)  # [num_nodes_at_final_snapshots]

    return temporal_data


# ── Demo / Testing ───────────────────────────────────────────────────────────

async def main():
    """Demo: Build temporal dataset."""
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 4.4 — Temporal Graph Dataset Construction")
    print("=" * 70)

    try:
        import torch_geometric
        print(f"✅ PyTorch Geometric: {torch_geometric.__version__}")
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        return

    builder = TemporalGraphDatasetBuilder()

    try:
        print("\n📥 Fetching graph topology...")
        service_names, edges, name_to_idx = builder.fetch_dependency_graph()
        print(f"   Nodes: {len(service_names)}, Edges: {len(edges)}")

        print("\n🔬 Building temporal samples from incidents...")
        samples = await builder.build_temporal_samples(max_incidents=20)

        if not samples:
            print("⚠️  No samples built. Need resolved incidents with confirmed root cause.")
            return

        print(f"   Built {len(samples)} temporal samples")
        print(f"   Snapshots per sample: {len(samples[0].snapshots)}")
        print(f"   Snapshot interval: {builder.snapshot_interval}")
        print(f"   History window: {builder.history_window}")

        # Inspect first sample
        sample = samples[0]
        print(f"\n📌 Sample: {sample.incident_id}")
        print(f"   Failure time: {sample.failure_time}")
        print(f"   Root cause: {sample.root_cause_service}")
        print(f"   Snapshots:")
        for i, snap in enumerate(sample.snapshots[:3]):
            print(f"     {i}: t={snap.timestamp.strftime('%H:%M:%S')} "
                  f"nodes={snap.node_features.shape[0]} "
                  f"edges={snap.edge_index.shape[1]} "
                  f"feats={snap.node_features.shape[1]}")
        print(f"     ... ({len(sample.snapshots)} total)")

        # Convert to PyG format
        print("\n🔄 Converting to PyG TemporalData...")
        temporal_data = convert_to_tgn_format(samples)
        print(f"   Events: {temporal_data.src.shape[0]}")
        print(f"   Time range: {temporal_data.t.min():.0f} to {temporal_data.t.max():.0f}")
        print(f"   Message dim: {temporal_data.msg.shape[1]}")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        builder.close()

    print("\n✅ Step 4.4 complete!")
    print("\nNext: Step 4.5 — Train Temporal GNN (ml/gnn/train_temporal_gnn.py)")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())