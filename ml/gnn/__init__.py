"""
GNN Module for AI Incident Commander
=====================================
Milestone 4.A — GNN-based Root Cause v3

This module contains:
- graph_dataset.py: Converts Neo4j graph + telemetry into PyTorch Geometric Data objects
- train_graphsage.py: Trains GraphSAGE model for root cause prediction
- train_gat.py: Trains Graph Attention Network (GAT) with attention visualization

Usage:
    from ml.gnn.graph_dataset import GraphDatasetBuilder, IncidentGraphSample
    from ml.gnn.train_graphsage import GraphSAGEModel, train
    from ml.gnn.train_gat import GATModel, train
"""

__version__ = "0.1.0"
__milestone__ = "4.A"