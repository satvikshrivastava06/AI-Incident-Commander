"""
Train XGBoost Classifier for Root Cause Analysis — Step 3.3
============================================================
Trains a gradient boosting classifier to predict which service caused
an incident based on telemetry, graph topology, and deployment timing.

Why XGBoost?
------------
- Handles mixed feature types (continuous + categorical)
- Built-in regularization → less overfitting
- Feature importance scores → interpretability
- Fast training on small-to-medium datasets
- Industry standard for tabular data

Training Pipeline:
------------------
1. Load labeled incidents from the database
2. Extract features for each incident-service pair
3. Build training matrix (X = features, y = is_root_cause)
4. Split train/test (80/20)
5. Train XGBoost classifier
6. Evaluate: precision, recall, F1 score
7. Save model + feature names + metrics

Learning Objective:
  Supervised classification, train/test split, precision/recall.
"""

import os
import json
import pickle
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Dict, Any

import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.metrics import classification_report, confusion_matrix, precision_recall_fscore_support
import xgboost as xgb

# Feature columns (must match features.py output)
FEATURE_COLUMNS = [
    "cpu_usage_delta",
    "mem_usage_delta",
    "latency_p95_delta",
    "error_rate_delta",
    "dependency_distance",
    "centrality",
    "in_degree",
    "out_degree",
    "time_since_deployment",
    "deployment_in_window",
]

# Hyperparameters
XGBOOST_PARAMS = {
    "max_depth": 4,
    "learning_rate": 0.1,
    "n_estimators": 100,
    "objective": "binary:logistic",
    "eval_metric": "logloss",
    "random_state": 42,
    "use_label_encoder": False,
}

def load_training_data(data_path: str = "data/labeled_incidents.csv") -> pd.DataFrame:
    """
    Load labeled incident data from CSV.

    Expected columns:
    - incident_id: UUID of the incident
    - service_name: Service being evaluated
    - is_root_cause: 1 if this service caused the incident, 0 otherwise
    - cpu_usage_delta: Normalized CPU spike
    - mem_usage_delta: Normalized memory spike
    - latency_p95_delta: Normalized latency spike
    - error_rate_delta: Normalized error rate increase
    - dependency_distance: Graph distance from anomaly origin
    - centrality: Betweenness centrality
    - in_degree: Number of callers
    - out_degree: Number of callees
    - time_since_deployment: Seconds since last deployment
    - deployment_in_window: Binary flag (1 = deployed within 1hr)
    """
    if not Path(data_path).exists():
        raise FileNotFoundError(
            f"Training data not found at {data_path}. "
            f"Run chaos experiments and label incidents first."
        )

    df = pd.read_csv(data_path)
    print(f"✅ Loaded {len(df)} training examples from {data_path}")
    print(f"   Positive examples (root causes): {df['is_root_cause'].sum()}")
    print(f"   Negative examples: {(~df['is_root_cause'].astype(bool)).sum()}")

    return df

def prepare_features(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.Series]:
    """
    Extract feature matrix X and target vector y.
    """
    X = df[FEATURE_COLUMNS].copy()
    y = df["is_root_cause"].astype(int)

    # Handle missing values (shouldn't happen, but defensive)
    X = X.fillna(0.0)

    print(f"\n📊 Feature matrix shape: {X.shape}")
    print(f"   Features: {list(X.columns)}")

    return X, y

def train_xgboost_model(X_train, y_train, X_test, y_test) -> xgb.XGBClassifier:
    """
    Train XGBoost classifier with early stopping.
    """
    print("\n🚀 Training XGBoost classifier...")

    model = xgb.XGBClassifier(**XGBOOST_PARAMS)

    # Train with early stopping on validation set
    model.fit(
        X_train,
        y_train,
        eval_set=[(X_test, y_test)],
        verbose=False
    )

    print(f"✅ Training complete. Best iteration: {model.best_iteration}")

    return model

def evaluate_model(model, X_test, y_test) -> Dict[str, Any]:
    """
    Evaluate model performance and return metrics.
    """
    print("\n📈 Evaluating model on test set...")

    # Predictions
    y_pred = model.predict(X_test)
    y_pred_proba = model.predict_proba(X_test)[:, 1]

    # Confusion matrix
    cm = confusion_matrix(y_test, y_pred)
    tn, fp, fn, tp = cm.ravel()

    # Precision, recall, F1
    precision, recall, f1, support = precision_recall_fscore_support(
        y_test, y_pred, average='binary'
    )

    # Classification report
    report = classification_report(y_test, y_pred, output_dict=True)

    metrics = {
        "confusion_matrix": {
            "true_positives": int(tp),
            "false_positives": int(fp),
            "false_negatives": int(fn),
            "true_negatives": int(tn),
        },
        "precision": float(precision),
        "recall": float(recall),
        "f1_score": float(f1),
        "accuracy": float(report["accuracy"]),
        "test_samples": len(y_test),
        "positive_samples": int(y_test.sum()),
    }

    print("\n" + "="*70)
    print("EVALUATION RESULTS")
    print("="*70)
    print(f"Accuracy:   {metrics['accuracy']:.2%}")
    print(f"Precision:  {metrics['precision']:.2%}")
    print(f"Recall:     {metrics['recall']:.2%}")
    print(f"F1 Score:   {metrics['f1_score']:.2%}")
    print("\nConfusion Matrix:")
    print(f"  True Positives:  {tp}")
    print(f"  False Positives: {fp}")
    print(f"  False Negatives: {fn}")
    print(f"  True Negatives:  {tn}")
    print("="*70)

    return metrics

def get_feature_importance(model, feature_names: List[str]) -> pd.DataFrame:
    """
    Extract and rank feature importance.
    """
    importance = model.feature_importances_
    feature_importance = pd.DataFrame({
        'feature': feature_names,
        'importance': importance
    }).sort_values('importance', ascending=False)

    print("\n🎯 Feature Importance (Top 5):")
    for idx, row in feature_importance.head(5).iterrows():
        print(f"   {row['feature']:<25s} {row['importance']:.4f}")

    return feature_importance

def save_model_artifacts(
    model,
    feature_names: List[str],
    metrics: Dict[str, Any],
    feature_importance: pd.DataFrame,
    output_dir: str = "ml/rca-models/artifacts"
):
    """
    Save model, feature names, metrics, and importance scores.
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # Save model
    model_path = output_path / f"xgboost_model_{timestamp}.pkl"
    with open(model_path, 'wb') as f:
        pickle.dump(model, f)
    print(f"\n💾 Saved model to: {model_path}")

    # Save feature names
    features_path = output_path / f"feature_names_{timestamp}.json"
    with open(features_path, 'w') as f:
        json.dump(feature_names, f, indent=2)
    print(f"💾 Saved feature names to: {features_path}")

    # Save metrics
    metrics_path = output_path / f"metrics_{timestamp}.json"
    with open(metrics_path, 'w') as f:
        json.dump({
            "model": "xgboost",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "hyperparameters": XGBOOST_PARAMS,
            "metrics": metrics,
        }, f, indent=2)
    print(f"💾 Saved metrics to: {metrics_path}")

    # Save feature importance
    importance_path = output_path / f"feature_importance_{timestamp}.csv"
    feature_importance.to_csv(importance_path, index=False)
    print(f"💾 Saved feature importance to: {importance_path}")

    # Also save as "latest" for easy loading
    latest_model_path = output_path / "xgboost_model_latest.pkl"
    with open(latest_model_path, 'wb') as f:
        pickle.dump(model, f)

    latest_features_path = output_path / "feature_names_latest.json"
    with open(latest_features_path, 'w') as f:
        json.dump(feature_names, f, indent=2)

    print(f"\n✅ Model artifacts saved. Latest model at: {latest_model_path}")

def main():
    """
    Main training pipeline.
    """
    print("\n" + "="*70)
    print("XGBoost Root Cause Analysis Model Training")
    print("="*70 + "\n")

    # 1. Load data
    data_path = "ml/rca-models/data/labeled_incidents.csv"
    df = load_training_data(data_path)

    # 2. Prepare features
    X, y = prepare_features(df)

    # 3. Train/test split (80/20)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    print(f"\n📂 Data split:")
    print(f"   Training set:   {len(X_train)} samples ({y_train.sum()} positive)")
    print(f"   Test set:       {len(X_test)} samples ({y_test.sum()} positive)")

    # 4. Train model
    model = train_xgboost_model(X_train, y_train, X_test, y_test)

    # 5. Evaluate
    metrics = evaluate_model(model, X_test, y_test)

    # 6. Feature importance
    feature_importance = get_feature_importance(model, FEATURE_COLUMNS)

    # 7. Save artifacts
    save_model_artifacts(model, FEATURE_COLUMNS, metrics, feature_importance)

    print("\n✅ Training pipeline complete!")
    print("\nNext steps:")
    print("  1. Review feature importance and metrics")
    print("  2. Compare with LightGBM (train_lightgbm.py)")
    print("  3. Deploy best model to backend/rootcause-engine")

if __name__ == "__main__":
    main()
