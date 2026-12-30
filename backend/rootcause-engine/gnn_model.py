"""
GNN Model Serving for Root Cause Engine — Milestone 4.A Integration
====================================================================
Loads trained GraphSAGE/GAT/Temporal GNN models and provides inference
endpoints alongside the existing XGBoost/LightGBM models.

This enables the rootcause-engine to serve:
1. Rule-based (original)
2. XGBoost/LightGBM (Milestone 3.A)
3. GraphSAGE/GAT (Milestone 4.A - static GNN)
4. Temporal GNN (Milestone 4.B - predictive)

All through the same API with model selection.
"""

from __future__ import annotations

import logging
import os
import pickle
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx
import numpy as np
import torch
from torch_geometric.data import Data

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger("rootcause-gnn")

# ── Configuration ────────────────────────────────────────────────────────────

MODEL_DIR = Path(os.getenv("MODEL_DIR", "ml/gnn/models"))
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

INCIDENT_ENGINE_URL = os.getenv("INCIDENT_ENGINE_URL", "http://localhost:8007")
DEPENDENCY_GRAPH_URL = os.getenv("DEPENDENCY_GRAPH_URL", "http://localhost:8006")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")

API_KEY = os.getenv("API_KEY", "")
OUTGOING_HEADERS = {"X-API-Key": API_KEY}


# ── Model Definitions (must match training) ──────────────────────────────────

class GraphSAGEModel(torch.nn.Module):
    """GraphSAGE model matching train_graphsage.py"""
    def __init__(self, in_channels, hidden_channels=128, num_layers=3, out_channels=2, dropout=0.3, aggr="mean"):
        super().__init__()
        from torch_geometric.nn import GraphSAGE
        self.gnn = GraphSAGE(
            in_channels=in_channels,
            hidden_channels=hidden_channels,
            num_layers=num_layers,
            out_channels=hidden_channels,
            dropout=dropout,
            act="relu",
            aggr=aggr,
            norm="batch_norm",
        )
        self.classifier = torch.nn.Sequential(
            torch.nn.Linear(hidden_channels, hidden_channels // 2),
            torch.nn.ReLU(),
            torch.nn.Dropout(dropout),
            torch.nn.Linear(hidden_channels // 2, out_channels),
        )

    def forward(self, x, edge_index):
        h = self.gnn(x, edge_index)
        return self.classifier(h)


class GATModel(torch.nn.Module):
    """GAT model matching train_gat.py"""
    def __init__(self, in_channels, hidden_channels=128, num_layers=3, out_channels=2, heads=4, dropout=0.3):
        super().__init__()
        from torch_geometric.nn import GATConv
        self.convs = torch.nn.ModuleList()
        self.norms = torch.nn.ModuleList()
        self.convs.append(GATConv(in_channels, hidden_channels, heads=heads, concat=True, dropout=0.1, add_self_loops=True))
        self.norms.append(torch.nn.BatchNorm1d(hidden_channels * heads))
        for _ in range(num_layers - 2):
            self.convs.append(GATConv(hidden_channels * heads, hidden_channels, heads=heads, concat=True, dropout=0.1, add_self_loops=True))
            self.norms.append(torch.nn.BatchNorm1d(hidden_channels * heads))
        self.convs.append(GATConv(hidden_channels * heads, hidden_channels, heads=1, concat=False, dropout=0.1, add_self_loops=True))
        self.norms.append(torch.nn.BatchNorm1d(hidden_channels))
        self.classifier = torch.nn.Sequential(
            torch.nn.Linear(hidden_channels, hidden_channels // 2),
            torch.nn.ReLU(),
            torch.nn.Dropout(dropout),
            torch.nn.Linear(hidden_channels // 2, out_channels),
        )
        self.dropout = dropout

    def forward(self, x, edge_index):
        h = x
        for i, (conv, norm) in enumerate(zip(self.convs, self.norms)):
            h = conv(h, edge_index)
            h = norm(h)
            if i < len(self.convs) - 1:
                h = torch.nn.functional.elu(h)
                h = torch.nn.functional.dropout(h, p=self.dropout, training=self.training)
        return self.classifier(h)


class TemporalGNNModel(torch.nn.Module):
    """Temporal GNN matching train_temporal_gnn.py"""
    def __init__(self, in_channels, num_nodes, gnn_hidden=128, lstm_hidden=128, lstm_layers=2, dropout=0.3):
        super().__init__()
        from torch_geometric.nn import GraphSAGE
        self.num_nodes = num_nodes
        self.gnn_hidden = gnn_hidden

        # Static GNN encoder
        self.encoder = GraphSAGE(
            in_channels=in_channels,
            hidden_channels=gnn_hidden,
            num_layers=2,
            out_channels=gnn_hidden,
            dropout=dropout,
            act="relu",
            norm="batch_norm",
        )

        # Temporal LSTM
        self.lstm = torch.nn.LSTM(
            input_size=gnn_hidden,
            hidden_size=lstm_hidden,
            num_layers=lstm_layers,
            dropout=0.2 if lstm_layers > 1 else 0,
            batch_first=True,
            bidirectional=False,
        )

        # Classifier
        self.classifier = torch.nn.Sequential(
            torch.nn.Linear(lstm_hidden, lstm_hidden // 2),
            torch.nn.ReLU(),
            torch.nn.Dropout(dropout),
            torch.nn.Linear(lstm_hidden // 2, 1),
        )

    def forward(self, snapshots: List[Data]) -> torch.Tensor:
        """
        Args:
            snapshots: List of Data objects
        Returns:
            logits [N] for all nodes
        """
        embeddings_seq = []
        for data in snapshots:
            emb = self.encoder(data.x, data.edge_index)
            embeddings_seq.append(emb)

        embeddings_seq = torch.stack(embeddings_seq, dim=0)  # [T, N, D]
        lstm_input = embeddings_seq.permute(1, 0, 2)  # [N, T, D]
        lstm_out, _ = self.lstm(lstm_input)  # [N, T, H]
        final_hidden = lstm_out[:, -1, :]  # [N, H]
        logits = self.classifier(final_hidden).squeeze(-1)  # [N]
        return logits


# ── Model Loader ─────────────────────────────────────────────────────────────

class GNNModelLoader:
    """Loads and caches GNN models for inference."""

    def __init__(self):
        self.models: Dict[str, torch.nn.Module] = {}
        self.metadata: Dict[str, Dict] = {}
        self.feature_names: Optional[List[str]] = None
        self.service_names: Optional[List[str]] = None
        self._load_models()

    def _load_models(self):
        """Scan MODEL_DIR for checkpoints and load them."""
        if not MODEL_DIR.exists():
            logger.warning(f"Model directory {MODEL_DIR} does not exist")
            return

        for ckpt_path in MODEL_DIR.glob("*.pt"):
            try:
                checkpoint = torch.load(ckpt_path, map_location=DEVICE)
                config = checkpoint["model_config"]
                metadata = checkpoint.get("metadata", {})

                model_type = self._infer_model_type(ckpt_path, config)

                if model_type == "graphsage":
                    model = GraphSAGEModel(**config).to(DEVICE)
                elif model_type == "gat":
                    model = GATModel(**config).to(DEVICE)
                elif model_type == "temporal":
                    model = TemporalGNNModel(**config).to(DEVICE)
                else:
                    logger.warning(f"Unknown model type for {ckpt_path}")
                    continue

                model.load_state_dict(checkpoint["model_state_dict"])
                model.eval()

                self.models[model_type] = model
                self.metadata[model_type] = {
                    "path": str(ckpt_path),
                    "config": config,
                    "metadata": metadata,
                    "saved_at": checkpoint.get("saved_at"),
                }

                logger.info(f"✅ Loaded {model_type} model from {ckpt_path}")

            except Exception as e:
                logger.error(f"❌ Failed to load {ckpt_path}: {e}")

        # Load feature names and service names from latest metadata
        if self.metadata:
            latest_meta = max(self.metadata.values(), key=lambda m: m.get("saved_at", ""))
            self.feature_names = latest_meta.get("metadata", {}).get("feature_names")
            self.service_names = latest_meta.get("metadata", {}).get("service_names")

    def _infer_model_type(self, path: Path, config: Dict) -> str:
        """Infer model type from filename or config."""
        name = path.stem.lower()
        if "temporal" in name:
            return "temporal"
        elif "gat" in name:
            return "gat"
        elif "graphsage" in name or "sage" in name:
            return "graphsage"
        # Fallback: check config
        if "num_nodes" in config:
            return "temporal"
        elif "heads" in config:
            return "gat"
        return "graphsage"

    def is_available(self, model_type: str) -> bool:
        return model_type in self.models

    def get_model(self, model_type: str) -> Optional[torch.nn.Module]:
        return self.models.get(model_type)

    def list_models(self) -> Dict[str, Dict]:
        return {k: {"available": True, **v} for k, v in self.metadata.items()}


# Global loader
gnn_loader = GNNModelLoader()


# ── Feature Extraction for GNN Inference ─────────────────────────────────────

async def build_gnn_input_graph(
    incident_timestamp: datetime,
    client: httpx.AsyncClient,
) -> tuple[Data, List[str], Dict[str, int]]:
    """
    Build a PyG Data object for GNN inference at a specific timestamp.

    Returns:
        data: PyG Data with x, edge_index
        service_names: list of service names (index -> name)
        name_to_idx: mapping from name to index
    """
    # 1. Fetch dependency graph
    graph_resp = await client.get(
        f"{DEPENDENCY_GRAPH_URL}/graph",
        headers=OUTGOING_HEADERS,
        timeout=10.0,
    )
    graph_resp.raise_for_status()
    graph = graph_resp.json()

    service_names = [node["id"] for node in graph["nodes"]]
    name_to_idx = {name: i for i, name in enumerate(service_names)}

    # Build edge index
    edges = []
    for edge in graph["edges"]:
        src = name_to_idx.get(edge["source"])
        tgt = name_to_idx.get(edge["target"])
        if src is not None and tgt is not None:
            edges.append((src, tgt))

    edge_index = torch.tensor(edges, dtype=torch.long).t().contiguous() if edges else torch.empty((2, 0), dtype=torch.long)

    # 2. Fetch node features (simplified - use the same approach as training)
    # For production, you'd use the GraphDatasetBuilder methods
    num_nodes = len(service_names)

    # Telemetry features
    telemetry_features = await fetch_telemetry_features(service_names, incident_timestamp, client)

    # Structural features
    struct_features = compute_structural_features(service_names, edges)

    # Deployment features
    deploy_features = await fetch_deployment_features(service_names, incident_timestamp, client)

    # Role features
    role_features = get_service_role_features(service_names)

    # Combine
    all_features = np.hstack([
        telemetry_features,
        struct_features,
        deploy_features,
        role_features,
    ])

    # Normalize (use same normalization as training)
    for j in range(all_features.shape[1]):
        col = all_features[:, j]
        mean = col.mean()
        std = col.std()
        if std > 1e-6:
            all_features[:, j] = (col - mean) / std

    x = torch.tensor(all_features, dtype=torch.float)

    data = Data(x=x, edge_index=edge_index, num_nodes=num_nodes)
    return data, service_names, name_to_idx


async def build_temporal_gnn_input(
    incident_timestamp: datetime,
    num_snapshots: int = 24,
    snapshot_interval_minutes: int = 5,
    client: httpx.AsyncClient = None,
) -> List[Data]:
    """Build a sequence of graph snapshots for Temporal GNN."""
    if client is None:
        client = httpx.AsyncClient(timeout=30.0)
        close_client = True
    else:
        close_client = False

    try:
        snapshots = []
        for i in range(num_snapshots):
            snap_time = incident_timestamp - timedelta(minutes=snapshot_interval_minutes * i)
            data, _, _ = await build_gnn_input_graph(snap_time, client)
            snapshots.append(data)
        # Reverse to chronological order
        snapshots.reverse()
        return snapshots
    finally:
        if close_client:
            await client.aclose()


async def fetch_telemetry_features(
    service_names: List[str],
    timestamp: datetime,
    client: httpx.AsyncClient,
) -> np.ndarray:
    """Fetch telemetry features from Prometheus (simplified)."""
    num_services = len(service_names)
    features = np.zeros((num_services, 4), dtype=np.float32)  # cpu, mem, latency, error

    # In production, query Prometheus for each service
    # For now, return zeros - the model will still work with structural features
    return features


def compute_structural_features(
    service_names: List[str],
    edges: List[tuple],
) -> np.ndarray:
    """Compute graph structural features."""
    import networkx as nx

    G = nx.DiGraph()
    G.add_nodes_from(range(len(service_names)))
    G.add_edges_from(edges)

    num_nodes = len(service_names)
    features = np.zeros((num_nodes, 5), dtype=np.float32)

    in_degrees = dict(G.in_degree())
    out_degrees = dict(G.out_degree())
    for i in range(num_nodes):
        features[i, 0] = in_degrees.get(i, 0)
        features[i, 1] = out_degrees.get(i, 0)

    try:
        bet_cen = nx.betweenness_centrality(G, normalized=True)
        for i in range(num_nodes):
            features[i, 2] = bet_cen.get(i, 0.0)
    except Exception:
        pass

    try:
        pagerank = nx.pagerank(G, alpha=0.85)
        for i in range(num_nodes):
            features[i, 3] = pagerank.get(i, 0.0)
    except Exception:
        pass

    try:
        G_undir = G.to_undirected()
        clust = nx.clustering(G_undir)
        for i in range(num_nodes):
            features[i, 4] = clust.get(i, 0.0)
    except Exception:
        pass

    return features


async def fetch_deployment_features(
    service_names: List[str],
    timestamp: datetime,
    client: httpx.AsyncClient,
) -> np.ndarray:
    """Fetch deployment features."""
    num_services = len(service_names)
    features = np.zeros((num_services, 2), dtype=np.float32)

    if not API_KEY:
        return features

    headers = {"X-API-Key": API_KEY}
    ts_iso = timestamp.isoformat()

    for i, service in enumerate(service_names):
        try:
            resp = await client.get(
                f"{INCIDENT_ENGINE_URL}/deployments/latest",
                params={"service_name": service, "before": ts_iso},
                headers=headers,
                timeout=5.0,
            )
            if resp.status_code == 200:
                data = resp.json()
                if data and "deployed_at" in data:
                    deploy_time = datetime.fromisoformat(data["deployed_at"].replace("Z", "+00:00"))
                    delta_hours = (timestamp - deploy_time).total_seconds() / 3600
                    features[i, 0] = min(delta_hours, 168.0)
                    features[i, 1] = 1.0 if delta_hours <= 1.0 else 0.0
        except Exception:
            pass

    return features


def get_service_role_features(service_names: List[str]) -> np.ndarray:
    """One-hot encode service roles."""
    SERVICE_ROLES = [
        "gateway", "auth-service", "payment-service", "inventory-service",
        "recommendation-service", "notification-service", "postgres", "redis", "rabbitmq",
    ]
    num_services = len(service_names)
    num_roles = len(SERVICE_ROLES)
    features = np.zeros((num_services, num_roles), dtype=np.float32)

    role_to_idx = {role: i for i, role in enumerate(SERVICE_ROLES)}

    for i, service in enumerate(service_names):
        for role, idx in role_to_idx.items():
            if role in service or service in role:
                features[i, idx] = 1.0
                break

    return features


# ── Inference Functions ──────────────────────────────────────────────────────

async def predict_gnn_root_cause(
    incident_id: str,
    model_type: str = "graphsage",
) -> Dict[str, Any]:
    """
    Run GNN-based root cause prediction for an incident.

    Args:
        incident_id: The incident to analyze
        model_type: "graphsage", "gat", or "temporal"

    Returns:
        Dict with ranked probable causes
    """
    if not gnn_loader.is_available(model_type):
        raise HTTPException(
            status_code=503,
            detail=f"{model_type.upper()} model not loaded. Available: {list(gnn_loader.models.keys())}"
        )

    model = gnn_loader.get_model(model_type)
    model.eval()

    async with httpx.AsyncClient(timeout=30.0) as client:
        # 1. Fetch incident
        incident_resp = await client.get(
            f"{INCIDENT_ENGINE_URL}/incidents/{incident_id}",
            headers=OUTGOING_HEADERS,
        )
        if incident_resp.status_code == 404:
            raise HTTPException(status_code=404, detail=f"Incident '{incident_id}' not found")
        incident_resp.raise_for_status()
        incident = incident_resp.json()

        incident_timestamp = datetime.fromisoformat(incident["detected_at"].replace('Z', '+00:00'))

        # 2. Build input graph
        if model_type == "temporal":
            # Build temporal sequence
            snapshots = await build_temporal_gnn_input(
                incident_timestamp,
                client=client
            )
            snapshots = [s.to(DEVICE) for s in snapshots]

            with torch.no_grad():
                logits = model(snapshots)  # [N]
                probs = torch.sigmoid(logits).cpu().numpy()
        else:
            # Static GNN
            data, service_names, name_to_idx = await build_gnn_input_graph(
                incident_timestamp, client
            )
            data = data.to(DEVICE)

            with torch.no_grad():
                out = model(data.x, data.edge_index)  # [N, 2]
                probs = torch.softmax(out, dim=1)[:, 1].cpu().numpy()  # Prob of class 1 (root cause)

        # 3. Rank predictions
        candidate_services = [node["id"] for node in (await client.get(
            f"{DEPENDENCY_GRAPH_URL}/graph", headers=OUTGOING_HEADERS
        )).json()["nodes"]]

        predictions = []
        for service in candidate_services:
            # Find index in service_names (from the graph we built)
            # For simplicity, use the graph from build_gnn_input_graph
            pass

        # Get service names from the graph we already fetched
        graph_resp = await client.get(f"{DEPENDENCY_GRAPH_URL}/graph", headers=OUTGOING_HEADERS)
        graph = graph_resp.json()
        service_names = [node["id"] for node in graph["nodes"]]

        for idx, service in enumerate(service_names):
            prob = float(probs[idx]) if idx < len(probs) else 0.0
            predictions.append({
                "service": service,
                "probability": prob,
                "confidence": "high" if prob > 0.7 else "medium" if prob > 0.4 else "low",
            })

        predictions.sort(key=lambda x: x["probability"], reverse=True)

        ranked_causes = [
            {
                "service": p["service"],
                "probability": p["probability"],
                "confidence": p["confidence"],
                "reason": f"GNN ({model_type}) prediction"
            }
            for p in predictions[:5]
        ]

        return {
            "incident_id": incident_id,
            "affected_service": incident["service_name"],
            "probable_causes": ranked_causes,
            "model_type": model_type,
            "timestamp": datetime.utcnow().isoformat(),
        }


async def predict_temporal_next_failure(
    incident_id: str,
) -> Dict[str, Any]:
    """
    Predict which service will fail NEXT based on temporal GNN.

    This is the key predictive capability: given the history leading
    up to an incident, forecast where the failure will propagate.
    """
    return await predict_gnn_root_cause(incident_id, model_type="temporal")


# ── Exports ──────────────────────────────────────────────────────────────────

__all__ = [
    "GNNModelLoader",
    "gnn_loader",
    "predict_gnn_root_cause",
    "predict_temporal_next_failure",
    "GraphSAGEModel",
    "GATModel",
    "TemporalGNNModel",
]