"""
Train Graph Attention Network (GAT) for Root Cause Prediction — Step 4.3
========================================================================
Trains a Graph Attention Network (GAT) as an alternative to GraphSAGE.

GAT uses ATTENTION mechanism to weight the importance of each neighbor's
features during aggregation, rather than uniform averaging (GraphSAGE mean)
or max-pooling. This allows the model to learn which neighbors are most
relevant for the root cause prediction.

Key Differences from GraphSAGE:
-------------------------------
1. ATTENTION WEIGHTS: Each edge gets a learned attention coefficient
   α_ij = softmax(LeakyReLU(a^T [Wh_i || Wh_j]))
   This means the model learns "payment-service's latency is more
   informative for root cause than notification-service's latency."

2. MULTI-HEAD ATTENTION: Like Transformers, GAT uses multiple attention
   heads and concatenates/averages them for stability.

3. TRANSDUCTIVE BY DEFAULT: Standard GAT operates on the full graph.
   For inductive capability, we use the same NeighborLoader approach
   but with GATConv layers.

4. MORE PARAMETERS: Attention mechanism adds parameters, so GAT can
   overfit on small datasets. Regularization (dropout, weight decay)
   is crucial.

When to Use GAT vs GraphSAGE:
-----------------------------
- GAT: When neighbor importance varies significantly (e.g., some
  dependencies are much more critical than others), and you have
  enough data to learn attention weights.
- GraphSAGE: When you need strong inductive bias, have limited data,
  or want faster training (no attention computation).

For root cause analysis, GAT is compelling because:
- The "blast radius" is naturally modeled by attention: services
  closer to the root cause should attend more to it.
- We can VISUALIZE attention weights to explain WHY the model
  predicted a certain service as root cause.

Learning Objective:
  Attention over graph neighborhoods; multi-head attention; GAT
  architecture; interpretability via attention visualization;
  comparison with GraphSAGE.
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
from torch_geometric.nn import GATConv

try:
    import mlflow
    MLFLOW_AVAILABLE = True
except ImportError:
    MLFLOW_AVAILABLE = False

from dotenv import load_dotenv
from graph_dataset import GraphDatasetBuilder, IncidentGraphSample

load_dotenv()

logger = logging.getLogger("train_gat")

# ── Configuration ────────────────────────────────────────────────────────────

MODEL_DIR = Path(os.getenv("MODEL_DIR", "ml/gnn/models"))
MODEL_DIR.mkdir(parents=True, exist_ok=True)

MLFLOW_TRACKING_URI = os.getenv("MLFLOW_TRACKING_URI", "http://localhost:5000")
MLFLOW_EXPERIMENT = os.getenv("MLFLOW_EXPERIMENT", "incident-commander-gnn")

# Model hyperparameters
HIDDEN_CHANNELS = 128
NUM_LAYERS = 3
HEADS = 4  # Number of attention heads
DROPOUT = 0.3
ATTENTION_DROPOUT = 0.1
LEARNING_RATE = 1e-3
WEIGHT_DECAY = 5e-4
EPOCHS = 100
EARLY_STOPPING_PATIENCE = 15

# Training configuration
BATCH_SIZE = 32
NUM_NEIGHBORS = [15, 10, 5]
DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")


class GATModel(nn.Module):
    """
    Graph Attention Network for node classification (root cause detection).

    Uses PyG's GATConv which implements the attention mechanism:
    α_ij = softmax_j(LeakyReLU(a^T [Wh_i || Wh_j]))

    Multi-head attention: each head learns different attention patterns,
    outputs are concatenated (or averaged on final layer).
    """

    def __init__(
        self,
        in_channels: int,
        hidden_channels: int = HIDDEN_CHANNELS,
        num_layers: int = NUM_LAYERS,
        out_channels: int = 2,  # Binary: root_cause vs not
        heads: int = HEADS,
        dropout: float = DROPOUT,
        attention_dropout: float = ATTENTION_DROPOUT,
    ):
        super().__init__()

        self.num_layers = num_layers
        self.dropout = dropout
        self.hidden_channels = hidden_channels

        # Build GAT layers
        self.convs = nn.ModuleList()
        self.norms = nn.ModuleList()

        # First layer: in_channels -> hidden_channels * heads (concat)
        self.convs.append(
            GATConv(
                in_channels,
                hidden_channels,
                heads=heads,
                dropout=attention_dropout,
                concat=True,  # Concatenate heads
                add_self_loops=True,
            )
        )
        self.norms.append(nn.BatchNorm1d(hidden_channels * heads))

        # Middle layers: hidden_channels * heads -> hidden_channels * heads
        for _ in range(num_layers - 2):
            self.convs.append(
                GATConv(
                    hidden_channels * heads,
                    hidden_channels,
                    heads=heads,
                    dropout=attention_dropout,
                    concat=True,
                    add_self_loops=True,
                )
            )
            self.norms.append(nn.BatchNorm1d(hidden_channels * heads))

        # Final layer: hidden_channels * heads -> hidden_channels (avg heads)
        self.convs.append(
            GATConv(
                hidden_channels * heads,
                hidden_channels,
                heads=1,  # Single head for final layer, average
                dropout=attention_dropout,
                concat=False,  # Average heads
                add_self_loops=True,
            )
        )
        self.norms.append(nn.BatchNorm1d(hidden_channels))

        # Classification head
        self.classifier = nn.Sequential(
            nn.Linear(hidden_channels, hidden_channels // 2),
            nn.ReLU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_channels // 2, out_channels),
        )

        # Store attention weights for visualization
        self.attention_weights = []

    def forward(
        self,
        x: torch.Tensor,
        edge_index: torch.Tensor,
        return_attention: bool = False,
    ) -> Tuple[torch.Tensor, Optional[List[torch.Tensor]]]:
        """
        Full graph forward pass.

        Args:
            x: Node features [N, F]
            edge_index: Edge index [2, E]
            return_attention: If True, return attention weights per layer

        Returns:
            logits [N, out_channels], attention_weights (list of [E, heads])
        """
        self.attention_weights = []
        h = x

        for i, (conv, norm) in enumerate(zip(self.convs, self.norms)):
            if return_attention and i < len(self.convs) - 1:
                # GATConv with return_attention_weights=True returns (out, (edge_index, alpha))
                h, (edge_idx, alpha) = conv(
                    h, edge_index, return_attention_weights=True
                )
                self.attention_weights.append(alpha)
            else:
                h = conv(h, edge_index)

            h = norm(h)
            if i < len(self.convs) - 1:  # No activation after final GAT layer
                h = F.elu(h)
                h = F.dropout(h, p=self.dropout, training=self.training)

        # Classification head
        logits = self.classifier(h)

        if return_attention:
            return logits, self.attention_weights
        return logits, None

    def get_embeddings(self, x: torch.Tensor, edge_index: torch.Tensor) -> torch.Tensor:
        """Extract node embeddings (before classification head)."""
        h = x
        for i, (conv, norm) in enumerate(zip(self.convs, self.norms)):
            h = conv(h, edge_index)
            h = norm(h)
            if i < len(self.convs) - 1:
                h = F.elu(h)
                h = F.dropout(h, p=self.dropout, training=self.training)
        return h


def compute_class_weights(samples: List[IncidentGraphSample]) -> torch.Tensor:
    """Compute class weights for imbalanced binary classification."""
    total_nodes = sum(s.data.num_nodes for s in samples)
    total_positives = len(samples)
    total_negatives = total_nodes - total_positives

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
    """Create NeighborLoader for each incident sample."""
    loaders = []
    for sample in samples:
        data = sample.data
        loader = NeighborLoader(
            data,
            num_neighbors=num_neighbors,
            batch_size=min(batch_size, data.num_nodes),
            shuffle=shuffle,
            input_nodes=None,
        )
        loaders.append(loader)
    return loaders


def train_epoch(
    model: GATModel,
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

            out, _ = model(batch.x, batch.edge_index)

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
    model: GATModel,
    samples: List[IncidentGraphSample],
    class_weights: torch.Tensor,
    device: torch.device = DEVICE,
    return_attention: bool = False,
) -> Dict[str, float]:
    """Evaluate on a list of incident samples."""
    model.eval()
    total_loss = 0.0
    total_correct = 0
    total_nodes = 0

    tp = fp = fn = tn = 0
    all_attention = []

    criterion = nn.CrossEntropyLoss(weight=class_weights)

    for sample in samples:
        data = sample.data.to(device)
        out, attn = model(data.x, data.edge_index, return_attention=return_attention)

        if return_attention and attn:
            all_attention.append({
                "incident_id": sample.incident_id,
                "service_names": sample.service_names,
                "root_cause_idx": sample.root_cause_index,
                "attention": [a.cpu().numpy() for a in attn],
            })

        loss = criterion(out, data.y)
        total_loss += loss.item() * data.num_nodes

        preds = out.argmax(dim=1)
        total_correct += (preds == data.y).sum().item()
        total_nodes += data.num_nodes

        tp += ((preds == 1) & (data.y == 1)).sum().item()
        fp += ((preds == 1) & (data.y == 0)).sum().item()
        fn += ((preds == 0) & (data.y == 1)).sum().item()
        tn += ((preds == 0) & (data.y == 0)).sum().item()

    avg_loss = total_loss / max(total_nodes, 1)
    accuracy = total_correct / max(total_nodes, 1)

    precision = tp / max(tp + fp, 1)
    recall = tp / max(tp + fn, 1)
    f1 = 2 * precision * recall / max(precision + recall, 1e-8)

    result = {
        "loss": avg_loss,
        "accuracy": accuracy,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
    }

    if return_attention:
        result["attention_weights"] = all_attention

    return result


def train(
    train_samples: List[IncidentGraphSample],
    val_samples: List[IncidentGraphSample],
    in_channels: int,
    epochs: int = EPOCHS,
    lr: float = LEARNING_RATE,
    weight_decay: float = WEIGHT_DECAY,
    patience: int = EARLY_STOPPING_PATIENCE,
    use_mlflow: bool = False,
) -> Tuple[GATModel, Dict[str, List[float]]]:
    """Full training loop with early stopping and MLflow logging."""
    logger.info(f"Training on {len(train_samples)} incidents, validating on {len(val_samples)}")
    logger.info(f"Device: {DEVICE}")

    class_weights = compute_class_weights(train_samples)

    model = GATModel(in_channels=in_channels).to(DEVICE)
    logger.info(f"Model parameters: {sum(p.numel() for p in model.parameters()):,}")

    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=weight_decay)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="max", factor=0.5, patience=5, verbose=True
    )

    train_loaders = create_data_loaders(train_samples, shuffle=True)
    val_loaders = create_data_loaders(val_samples, shuffle=False)

    if use_mlflow and MLFLOW_AVAILABLE:
        mlflow.set_tracking_uri(MLFLOW_TRACKING_URI)
        mlflow.set_experiment(MLFLOW_EXPERIMENT)
        mlflow.start_run()
        mlflow.log_params({
            "model_type": "GAT",
            "hidden_channels": HIDDEN_CHANNELS,
            "num_layers": NUM_LAYERS,
            "heads": HEADS,
            "dropout": DROPOUT,
            "attention_dropout": ATTENTION_DROPOUT,
            "learning_rate": LEARNING_RATE,
            "weight_decay": WEIGHT_DECAY,
            "batch_size": BATCH_SIZE,
            "num_neighbors": str(NUM_NEIGHBORS),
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
        train_metrics = train_epoch(model, train_loaders, optimizer, class_weights)
        val_metrics = evaluate(model, val_samples, class_weights)

        scheduler.step(val_metrics["f1"])

        history["train_loss"].append(train_metrics["loss"])
        history["train_acc"].append(train_metrics["accuracy"])
        history["val_loss"].append(val_metrics["loss"])
        history["val_acc"].append(val_metrics["accuracy"])
        history["val_f1"].append(val_metrics["f1"])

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

    if best_model_state is not None:
        model.load_state_dict(best_model_state)
        logger.info(f"Restored best model with val F1={best_val_f1:.4f}")

    if use_mlflow and MLFLOW_AVAILABLE:
        mlflow.pytorch.log_model(model, "gat_model")
        mlflow.end_run()

    return model, history


def save_model(
    model: GATModel,
    history: Dict,
    in_channels: int,
    metadata: Dict,
    path: Optional[Path] = None,
) -> Path:
    """Save model checkpoint with metadata."""
    if path is None:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        path = MODEL_DIR / f"gat_rootcause_{timestamp}.pt"

    checkpoint = {
        "model_state_dict": model.state_dict(),
        "model_config": {
            "in_channels": in_channels,
            "hidden_channels": HIDDEN_CHANNELS,
            "num_layers": NUM_LAYERS,
            "out_channels": 2,
            "heads": HEADS,
            "dropout": DROPOUT,
            "attention_dropout": ATTENTION_DROPOUT,
        },
        "history": history,
        "metadata": metadata,
        "saved_at": datetime.now(timezone.utc).isoformat(),
    }

    torch.save(checkpoint, path)
    logger.info(f"Model saved to {path}")
    return path


def load_model(path: Path, device: torch.device = DEVICE) -> Tuple[GATModel, Dict]:
    """Load model checkpoint."""
    checkpoint = torch.load(path, map_location=device)
    config = checkpoint["model_config"]
    model = GATModel(**config).to(device)
    model.load_state_dict(checkpoint["model_state_dict"])
    model.eval()
    logger.info(f"Model loaded from {path}")
    return model, checkpoint


def visualize_attention(
    attention_data: List[Dict],
    top_k: int = 5,
) -> None:
    """
    Visualize attention weights for interpretability.

    Shows which edges the model attends to most when predicting
    the root cause.
    """
    print("\n" + "=" * 70)
    print("ATTENTION VISUALIZATION")
    print("=" * 70)

    for item in attention_data[:3]:  # Show first 3 incidents
        print(f"\n📌 Incident: {item['incident_id']}")
        print(f"   Root cause: {item['service_names'][item['root_cause_idx']]}")

        for layer_idx, attn in enumerate(item['attention']):
            # attn shape: [num_edges, num_heads]
            # Average across heads
            mean_attn = attn.mean(axis=1)
            # Get top-k edges by attention
            top_indices = np.argsort(mean_attn)[-top_k:][::-1]

            print(f"\n   Layer {layer_idx + 1} (top {top_k} attended edges):")
            for idx in top_indices:
                if idx < len(mean_attn):
                    # We need edge_index to know source/target
                    # This is simplified - in practice you'd track edge_index
                    print(f"     Edge {idx}: attention={mean_attn[idx]:.4f}")


# ── Comparison: GAT vs GraphSAGE ────────────────────────────────────────────

async def compare_models(
    test_samples: List[IncidentGraphSample],
    graphsage_path: Path,
    gat_path: Path,
) -> None:
    """
    Load both models and compare performance on test set.
    """
    from train_graphsage import GraphSAGEModel, evaluate as eval_sage

    print("\n" + "=" * 70)
    print("MODEL COMPARISON: GraphSAGE vs GAT")
    print("=" * 70)

    # Load GraphSAGE
    sage_model, sage_ckpt = load_model(graphsage_path)
    sage_in_channels = sage_ckpt["model_config"]["in_channels"]

    # Load GAT
    gat_model, gat_ckpt = load_model(gat_path)
    gat_in_channels = gat_ckpt["model_config"]["in_channels"]

    assert sage_in_channels == gat_in_channels

    # Compute class weights
    from train_graphsage import compute_class_weights
    class_weights = compute_class_weights(test_samples)

    # Evaluate both
    print("\n📊 Evaluating GraphSAGE...")
    sage_metrics = eval_sage(sage_model, test_samples, class_weights)

    print("\n📊 Evaluating GAT...")
    gat_metrics = evaluate(gat_model, test_samples, class_weights, return_attention=True)

    print("\n" + "-" * 70)
    print(f"{'Metric':<20} {'GraphSAGE':>12} {'GAT':>12} {'Diff':>10}")
    print("-" * 70)
    for metric in ["loss", "accuracy", "precision", "recall", "f1"]:
        sage_val = sage_metrics[metric]
        gat_val = gat_metrics[metric]
        diff = gat_val - sage_val
        print(f"{metric:<20} {sage_val:>12.4f} {gat_val:>12.4f} {diff:>+10.4f}")

    # Show attention visualization
    if "attention_weights" in gat_metrics:
        visualize_attention(gat_metrics["attention_weights"])

    print("\n✅ Comparison complete!")


# ── Demo / Testing ───────────────────────────────────────────────────────────

async def main():
    """Demo: Train GAT on incident data."""
    logging.basicConfig(level=logging.INFO)

    print("\n" + "=" * 70)
    print("Step 4.3 — Train Graph Attention Network (GAT) for Root Cause")
    print("=" * 70)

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
        print("\n📥 Building dataset from resolved incidents...")
        samples = await builder.build_incident_samples(max_incidents=200)

        if len(samples) < 10:
            print(f"⚠️  Only {len(samples)} samples available. Need more resolved incidents.")
            return

        train_samples, val_samples, test_samples = builder.split_dataset(samples)
        print(f"   Train: {len(train_samples)}, Val: {len(val_samples)}, Test: {len(test_samples)}")

        in_channels = train_samples[0].data.x.shape[1]
        print(f"   Input features: {in_channels}")

        print(f"\n🚀 Training GAT (epochs={EPOCHS}, heads={HEADS}, device={DEVICE})...")
        model, history = train(
            train_samples,
            val_samples,
            in_channels=in_channels,
            use_mlflow=MLFLOW_AVAILABLE,
        )

        print("\n📊 Final evaluation on test set...")
        from train_graphsage import compute_class_weights
        class_weights = compute_class_weights(train_samples)
        test_metrics = evaluate(model, test_samples, class_weights, return_attention=True)

        print(f"   Test Loss:   {test_metrics['loss']:.4f}")
        print(f"   Test Acc:    {test_metrics['accuracy']:.4f}")
        print(f"   Test Prec:   {test_metrics['precision']:.4f}")
        print(f"   Test Rec:    {test_metrics['recall']:.4f}")
        print(f"   Test F1:     {test_metrics['f1']:.4f}")

        # Visualize attention
        if "attention_weights" in test_metrics:
            visualize_attention(test_metrics["attention_weights"])

        metadata = {
            "num_train": len(train_samples),
            "num_val": len(val_samples),
            "num_test": len(test_samples),
            "test_metrics": test_metrics,
            "feature_names": builder.FEATURE_NAMES + [f"role_{r}" for r in builder.SERVICE_ROLES],
        }
        model_path = save_model(model, history, in_channels, metadata)
        print(f"\n💾 Model saved to: {model_path}")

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

    print("\n✅ Step 4.3 complete!")
    print("\nNext: Step 4.4 — Temporal Graph Networks (ml/gnn/temporal_dataset.py)")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())