"""
Train GraphSAGE for Root Cause Prediction — Step 4.2
=====================================================
Trains a GraphSAGE (Graph Sample and Aggregated) model to predict
the root cause service given a graph of service dependencies and
node features (telemetry, structural, deployment).

GraphSAGE learns to generate node embeddings by sampling and
aggregating features from a node's local neighborhood. This makes it
inductive — it can generalize to unseen nodes/graphs, unlike GCN
which is transductive.

Why GraphSAGE for Root Cause?
-----------------------------
1. INDUCTIVE: New services added to the graph don't require retraining.
   The learned aggregator functions generalize to new nodes.

2. SCALABLE: Neighborhood sampling means we don't need the full graph
   in every forward pass — works on massive graphs.

3. INTERPRETABLE: The attention weights (in GAT variant) or the
   aggregated neighbor features tell us WHICH neighbors contributed
   to the root cause prediction.

4. PROVEN: Used in production at Pinterest, Uber, etc. for similar
   node classification tasks.

Architecture:
-------------
Input: Node features [N, F] + Edge index [2, E]
Hidden layers: GraphSAGEConv layers with mean/max pooling aggregation
Output: Per-node logits [N, num_classes] where num_classes=2
        (root_cause vs not_root_cause)

For multi-class (which specific service is the cause), we could use
num_classes = num_services, but binary is simpler and works well
because typically only ONE service is the root cause per incident.

Training Objective:
-------------------
Binary cross-entropy per node. Since only 1 node is positive per
incident, we use class weighting or focal loss to handle imbalance.

Alternatively: treat as a graph-level classification where the
"graph" is the subgraph around the incident, but node-level is
more natural for our use case.

Learning Objective:
  Message-passing / graph neural network fundamentals; GraphSAGE
  architecture; inductive vs transductive; neighborhood sampling;
  PyTorch Geometric training loop.
"""

from __future__ import annotations

import logging
import os
import pickle
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from torch_geometric.data import Data
from torch_geometric.loader import NeighborLoader
from torch_geometric.nn import GraphSAGE

try:
    import mlflow
    MLFLOW_AVAILABLE = True
except ImportError:
    MLFLOW_AVAILABLE = False

from dotenv import load_dotenv
from graph_dataset import GraphDatasetBuilder, IncidentGraphSample

load_dotenv()

logger = logging.getLogger("train_graphsage")

# ── Configuration ────────────────────────────────────────────────────────────

MODEL_DIR = Path(os.getenv("MODEL_DIR", "ml/gnn/models"))
MODEL_DIR.mkdir(parents=True, exist_ok=True)

MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
MLFLOW_EXPERIMENT = os.getenv("MLFLOW_EXPERIMENT", "incident-commander-gnn")

# Model hyperparameters
HIDDEN_CHANNELS = 128
NUM_LAYERS = 3
DROPOUT = 0.3
AGGREGATOR = "mean"  # "mean", "max", "lstm"
LEARNING_RATE = 1e-3
WEIGHT_DECAY = 5e-4
EPOCHS = 100
EARLY_STOPPING_PATIENCE = 15

# Training configuration
BATCH_SIZE = 32  # Number of seed nodes per batch
NUM_NEIGHBORS = [15, 10, 5]  # Per-layer neighbor sampling
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")

# Class imbalance handling
POS_WEIGHT = 10.0  # Weight for positive class (root cause)


class GraphSAGEModel(nn.Module):
    """
    GraphSAGE model for node classification (root cause detection).

    Uses PyG's built-in GraphSAGE module which handles the
    neighborhood sampling and aggregation efficiently.
    """

    def __init__(
        self,
        in_channels: int,
        hidden_channels: int = HIDDEN_CHANNELS,
        num_layers: int = NUM_LAYERS,
        out_channels: int = 2,  # Binary: root_cause vs not
        dropout: float = DROPOUT,
        aggr: str = AGGREGATOR,
    ):
        super().__init__()

        self.num_layers = num_layers
        self.dropout = dropout

        # PyG's GraphSAGE handles all the message passing
        self.gnn = GraphSAGE(
            in_channels=in_channels,
            hidden_channels=hidden_channels,
            num_layers=num_layers,
            out_channels=hidden_channels,  # Output of GNN is hidden dim
            dropout=dropout,
            act="relu",
            aggr=aggr,
            norm="batch_norm",
        )

        # Classification head
        self.classifier = nn.Sequential(
            nn.Linear(hidden_channels, hidden_channels // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_channels // 2, out_channels),
        )

    def forward(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        """
        Full graph forward pass (for evaluation on small graphs).

        Args:
            x: Node features [N, F]
            edge_index: Edge index [2, E]

        Returns:
            Logits [N, out_channels]
        """
        h = self.gnn(x, edge_index)
        return self.classifier(h)

    def forward_sampled(
        self,
        x: torch.Tensor,
        edge_index: torch.Tensor,
        batch_size: int,
    ) -> torch.Tensor:
        """
        Forward pass using NeighborLoader sampling (for training on large graphs).

        This is handled automatically by NeighborLoader in the training loop.
        """
        return self.forward(x, edge_index)

    def get_embeddings(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        """Extract node embeddings (before classification head)."""
        return self.gnn(x, edge_index)


def compute_class_weights(samples: List[IncidentGraphSample]) -> torch.Tensor:
    """
    Compute class weights for imbalanced binary classification.

    Since each incident has exactly 1 positive node and (N-1) negatives,
    the positive class is extremely rare (~1/N).
    """
    total_nodes = sum(s.data.num_nodes for s in samples)
    total_positives = len(samples)  # One per incident
    total_negatives = total_nodes - total_positives

    # Weight = total / (num_classes * class_count)
    weight_pos = total_nodes / (2 * total_positives)
    weight_neg = total_nodes / (2 * total_negatives)

    logger.info(f"Class distribution: pos={total_positives}, neg={total_negatives}")
    logger.info(f"Class weights: pos={weight_pos:.2f}, neg={weight_neg:.2f}")

    return torch.tensor([weight_neg, weight_pos], dtype=torch.float, device=DEVICE)


def create_data_loaders(
    samples: List[IncidentGraphSample],
    batch_size: int = BATCH_SIZE,
    num_neighbors: List[int] = NUM_NEIGHBORS,
    shuffle: bool = True,
) -> List[NeighborLoader]:
    """
    Create NeighborLoader for each incident sample.

    Each incident is a separate graph, so we create one loader per incident.
    This is different from the typical single-graph setup.
    """
    loaders = []
    for sample in samples:
        data = sample.data
        # NeighborLoader samples subgraphs around seed nodes
        # We use all nodes as seeds since we want predictions for all
        loader = NeighborLoader(
            data,
            num_neighbors=num_neighbors,
            batch_size=min(batch_size, data.num_nodes),
            shuffle=shuffle,
            input_nodes=None,  # All nodes
        )
        loaders.append(loader)
    return loaders


def train_epoch(
    model: GraphSAGEModel,
    loaders: List[NeighborLoader],
    optimizer: torch.optim.Optimizer,
    class_weights: torch.Tensor,
    device: torch.device = DEVICE,
) -> Dict[str, float]:
    """Train for one epoch over all incident graphs."""
    model.train()
    total_loss = 0.0
    total_correct = 0
    total_nodes = 0

    criterion = nn.CrossEntropyLoss(weight=class_weights)

    for loader in loaders:
        for batch in loader:
            batch = batch.to(device)
            optimizer.zero_grad()

            # Forward pass
            out = model(batch.x, batch.edge_index)

            # Only compute loss on the batch's seed nodes (batch.batch_size)
            # The NeighborLoader puts seed nodes at the beginning
            seed_out = out[:batch.batch_size]
            seed_y = batch.y[:batch.batch_size]

            loss = criterion(seed_out, seed_y)
            loss.backward()
            optimizer.step()

            total_loss += loss.item() * batch.batch_size
            preds = seed_out.argmax(dim=1)
            total_correct += (preds == seed_y).sum().item()
            total_nodes += batch.batch_size

    avg_loss = total_loss / max(total_nodes, 1)
    accuracy = total_correct / max(total_nodes, 1)

    return {"loss": avg_loss, "accuracy": accuracy}


@torch.no_grad()
def evaluate(
    model: GraphSAGEModel,
    samples: List[IncidentGraphSample],
    class_weights: torch.Tensor,
    device: torch.device = DEVICE,
) -> Dict[str, float]:
    """Evaluate on a list of incident samples."""
    model.eval()
    total_loss = 0.0
    total_correct = 0
    total_nodes = 0

    # Per-class metrics
    tp = fp = fn = tn = 0

    criterion = nn.CrossEntropyLoss(weight=class_weights)

    for sample in samples:
        data = sample.data.to(device)
        out = model(data.x, data.edge_index)

        loss = criterion(out, data.y)
        total_loss += loss.item() * data.num_nodes

        preds = out.argmax(dim=1)
        total_correct += (preds == data.y).sum().item()
        total_nodes += data.num_nodes

        # Binary classification metrics
        # Positive class = 1 (root cause)
        tp += ((preds == 1) & (data.y == 1)).sum().item()
        fp += ((preds == 1) & (data.y == 0)).sum().item()
        fn += ((preds == 0) & (data.y == 1)).sum().item()
        tn += ((preds == 0) & (data.y == 0)).sum().item()

    avg_loss = total_loss / max(total_nodes, 1)
    accuracy = total_correct / max(total_nodes, 1)

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-8)

    return {
        "loss": avg_loss,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
    }


def train(
    train_samples: List[IncidentGraphSample],
    val_samples: List[IncidentGraphSample],
    in_channels: int,
    epochs: int = EPOCHS,
    lr: float = LEARNING_RATE,
    weight_decay: float = WEIGHT_DECAY,
    patience: int = EARLY_STOPPING_PATIENCE,
    use_mlflow: bool = False,
) -> Tuple[GraphSAGEModel, Dict[str, List[float]]]:
    """
    Full training loop with early stopping and MLflow logging.

    Returns the best model (by validation F1) and training history.
    """
    logger.info(f"Training on {len(train_samples)} incidents, validating on {len(val_samples)}")
    logger.info(f"Device: {DEVICE}")

    # Compute class weights from training data
    class_weights = compute_class_weights(train_samples)

    # Create model
    model = GraphSAGEModel(in_channels=in_channels).to(DEVICE)
    logger.info(f"Model parameters: {sum(p.numel() for p in model.parameters()):,}")

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="max", factor=0.5, patience=5, verbose=True
    )

    # Create data loaders
    train_loaders = create_data_loaders(train_samples, shuffle=True)
    val_loaders = create_data_loaders(val_samples, shuffle=False)

    # MLflow setup
    if use_mlflow and MLFLOW_AVAILABLE:
        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        mlflow.set_experiment(MLFLOW_EXPERIMENT)
        mlflow.start_run()
        mlflow.log_params({
            "hidden_channels": HIDDEN_CHANNELS,
            "num_layers": NUM_LAYERS,
            "dropout": DROPOUT,
            "aggregator": AGGREGATOR,
            "learning_rate": LEARNING_RATE,
            "weight_decay": WEIGHT_DECAY,
            "batch_size": BATCH_SIZE,
            "num_neighbors": str(NUM_NEIGHBORS),
            "pos_weight": POS_WEIGHT,
            "train_incidents": len(train_samples),
            "val_incidents": len(val_samples),
        })

    history = {
        "train_loss": [], "train_acc": [],
        "val_loss": [], "val_acc": [], "val_f1": [],
    }

    best_val_f1 = 0.0
    best_model_state = None
    epochs_no_improve = 0

    for epoch in range(1, epochs + 1):
        # Train
        train_metrics = train_epoch(model, train_loaders, optimizer, class_weights)

        # Validate
        val_metrics = evaluate(model, val_samples, class_weights)

        scheduler.step(val_metrics["f1"])

        # Record history
        history["train_loss"].append(train_metrics["loss"])
        history["train_acc"].append(train_metrics["accuracy"])
        history["val_loss"].append(val_metrics["loss"])
        history["val_acc"].append(val_metrics["accuracy"])
        history["val_f1"].append(val_metrics["f1"])

        # Log to MLflow
        if use_mlflow and MLFLOW_AVAILABLE:
            mlflow.log_metrics({
                "train_loss": train_metrics["loss"],
                "train_acc": train_metrics["accuracy"],
                "val_loss": val_metrics["loss"],
                "val_acc": val_metrics["accuracy"],
                "val_precision": val_metrics["precision"],
                "val_recall": val_metrics["recall"],
                "val_f1": val_metrics["f1"],
            }, step=epoch)

        # Early stopping check
        if val_metrics["f1"] > best_val_f1:
            best_val_f1 = val_metrics["f1"]
            best_model_state = {k: v.cpu().clone() for k, v in model.state_dict().items()}
            epochs_no_improve = 0
            logger.info(
                f"Epoch {epoch:3d} | "
                f"Train: loss={train_metrics['loss']:.4f} acc={train_metrics['accuracy']:.4f} | "
                f"Val: loss={val_metrics['loss']:.4f} acc={val_metrics['accuracy']:.4f} "
                f"F1={val_metrics['f1']:.4f} ⭐ NEW BEST"
            )
        else:
            epochs_no_improve += 1
            logger.info(
                f"Epoch {epoch:3d} | "
                f"Train: loss={train_metrics['loss']:.4f} acc={train_metrics['accuracy']:.4f} | "
                f"Val: loss={val_metrics['loss']:.4f} acc={val_metrics['accuracy']:.4f} "
                f"F1={val_metrics['f1']:.4f} (no improve: {epochs_no_improve})"
            )

        if epochs_no_improve >= patience:
            logger.info(f"Early stopping at epoch {epoch} (patience={patience})")
            break

    # Restore best model
    if best_model_state is not None:
        model.load_state_dict(best_model_state)
        logger.info(f"Restored best model with val F1={best_val_f1:.4f}")

    if use_mlflow and MLFLOW_AVAILABLE:
        # Log the model
        mlflow.pytorch.log_model(model, "graphsage_model")
        mlflow.end_run()

    return model, history


def save_model(
    model: GraphSAGEModel,
    history: Dict,
    in_channels: int,
    metadata: Dict,
    path: Optional[Path] = None,
) -> Path:
    """Save model checkpoint with metadata."""
    if path is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        path = MODEL_DIR / f"graphsage_rootcause_{timestamp}.pt"

    checkpoint = {
        "model_state_dict": model.state_dict(),
        "model_config": {
            "in_channels": in_channels,
            "hidden_channels": HIDDEN_CHANNELS,
            "num_layers": NUM_LAYERS,
            "out_channels": 2,
            "dropout": DROPOUT,
            "aggr": AGGREGATOR,
        },
        "history": history,
        "metadata": metadata,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }

    torch.save(checkpoint, path)
    logger.info(f"Model saved to {path}")
    return path


def load_model(path: Path, device: torch.device = DEVICE) -> Tuple[GraphSAGEModel, Dict]:
    """Load model checkpoint."""
    checkpoint = torch.load(path, map_location=device)
    config = checkpoint["model_config"]
    model = GraphSAGEModel(**config).to(device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    logger.info(f"Model loaded from {path}")
    return model, checkpoint


# ── Demo / Testing ───────────────────────────────────────────────────────────

async def main():
    """Demo: Train GraphSAGE on incident data."""
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 4.2 — Train GraphSAGE for Root Cause Prediction")
    print("=" * 70)

    # Check dependencies
    try:
        import torch_geometric
        print(f"✅ PyTorch Geometric: {torch_geometric.__version__}")
        print(f"✅ PyTorch: {torch.__version__}")
        print(f"✅ Device: {DEVICE}")
    except ImportError as e:
        print(f"❌ Missing dependency: {e}")
        return

    builder = GraphDatasetBuilder()

    try:
        # Build dataset
        print("\n📥 Building dataset from resolved incidents...")
        samples = await builder.build_incident_samples(max_incidents=200)

        if len(samples) < 10:
            print(f"⚠️  Only {len(samples)} samples available. Need more resolved incidents.")
            print("   Run traffic generator + anomaly detection + incident resolution first.")
            return

        # Split
        train_samples, val_samples, test_samples = builder.split_dataset(samples)
        print(f"   Train: {len(train_samples)}, Val: {len(val_samples)}, Test: {len(test_samples)}")

        # Get input dimension
        in_channels = train_samples[0].data.x.shape[1]
        print(f"   Input features: {in_channels}")

        # Train
        print(f"\n🚀 Training GraphSAGE (epochs={EPOCHS}, device={DEVICE})...")
        model, history = train(
            train_samples,
            val_samples,
            in_channels=in_channels,
            use_mlflow=MLFLOW_AVAILABLE,
        )

        # Final evaluation on test set
        print("\n📊 Final evaluation on test set...")
        class_weights = compute_class_weights(train_samples)
        test_metrics = evaluate(model, test_samples, class_weights)

        print(f"   Test Loss:   {test_metrics['loss']:.4f}")
        print(f"   Test Acc:    {test_metrics['accuracy']:.4f}")
        print(f"   Test Prec:   {test_metrics['precision']:.4f}")
        print(f"   Test Rec:    {test_metrics['recall']:.4f}")
        print(f"   Test F1:     {test_metrics['f1']:.4f}")
        print(f"   TP/FP/FN/TN: {test_metrics['tp']}/{test_metrics['fp']}/{test_metrics['fn']}/{test_metrics['tn']}")

        # Save model
        metadata = {
            "num_train": len(train_samples),
            "num_val": len(val_samples),
            "num_test": len(test_samples),
            "test_metrics": test_metrics,
            "feature_names": builder.FEATURE_NAMES + [f"role_{r}" for r in builder.SERVICE_ROLES],
        }
        model_path = save_model(model, history, in_channels, metadata)
        print(f"\n💾 Model saved to: {model_path}")

        # Show training curves
        print("\n📈 Training History:")
        for i, (tl, ta, vl, va, vf) in enumerate(zip(
            history["train_loss"], history["train_acc"],
            history["val_loss"], history["val_acc"], history["val_f1"]
        )):
            if i % 10 == 0 or i == len(history["train_loss"]) - 1:
                print(f"   Epoch {i+1:3d}: train_loss={tl:.4f} train_acc={ta:.4f} | val_loss={vl:.4f} val_acc={va:.4f} val_f1={vf:.4f}")

    except Exception as e:
        print(f"\n❌ Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        builder.close()

    print("\n✅ Step 4.2 complete!")
    print("\nNext: Step 4.3 — Train Graph Attention Network (ml/gnn/train_gat.py)")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())