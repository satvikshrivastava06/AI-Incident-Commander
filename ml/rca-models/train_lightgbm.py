"""
Train LightGBM Classifier for Root Cause Analysis — Step 3.4
==============================================================
Trains a LightGBM gradient boosting classifier and compares it with XGBoost.

Why LightGBM?
-------------
- Faster training than XGBoost on large datasets
- Lower memory footprint
- Histogram-based splitting → efficient on high-cardinality features
- Often achieves similar or better accuracy than XGBoost
- Leaf-wise growth vs level-wise (more aggressive, can overfit on small data)

Comparison Strategy:
--------------------
We train LightGBM with similar hyperparameters to XGBoost, then compare:
1. Training time
2. Test set accuracy/precision/recall/F1
3. Feature importance rankings
4. Model size

This teaches you that model selection is empirical — you can't know which
gradient boosting implementation works best until you try both.

Learning Objective:
  Comparing gradient-boosting implementations; overfitting on small data.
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
import lightgbm as lgb
import time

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

# Hyperparameters (roughly equivalent to XGBoost config)
LIGHTGBM_PARAMS = {
    "objective": "binary",
    "metric": "binary_logloss",
    "max_depth": 4,
    "learning_rate": 0.1,
    "num_leaves": 15,  # 2^4 - 1 (for max_depth=4)
    "n_estimators": 100,
    "random_state": 42,
    "verbosity": -1,
    "force_col_wise": True,  # Suppress warning on small datasets
}

def load_training_data(data_path: str = "data/labeled_incidents.csv") -> pd.DataFrame:
    """
    Load labeled incident data from CSV.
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

    # Handle missing values
    X = X.fillna(0.0)

    print(f"\n📊 Feature matrix shape: {X.shape}")
    print(f"   Features: {list(X.columns)}")

    return X, y

def train_lightgbm_model(X_train, y_train, X_test, y_test) -> lgb.LGBMClassifier:
    """
    Train LightGBM classifier with early stopping.
    """
    print("\n🚀 Training LightGBM classifier...")

    start_time = time.time()

    model = lgb.LGBMClassifier(**LIGHTGBM_PARAMS)

    # Train with early stopping
    model.fit(
        X_train,
        y_train,
        eval_set=[(X_test, y_test)],
        callbacks=[lgb.early_stopping(stopping_rounds=10, verbose=False)]
    )

    training_time = time.time() - start_time

    print(f"✅ Training complete in {training_time:.2f} seconds")
    print(f"   Best iteration: {model.best_iteration_}")

    return model, training_time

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

def compare_with_xgboost(lightgbm_metrics: Dict[str, Any], training_time: float):
    """
    Load XGBoost metrics and compare side-by-side.
    """
    xgb_metrics_path = Path("ml/rca-models/artifacts/metrics_latest.json")

    if not xgb_metrics_path.exists():
        print("\n⚠️  No XGBoost metrics found for comparison.")
        print("   Run train_xgboost.py first to enable comparison.")
        return

    with open(xgb_metrics_path, 'r') as f:
        xgb_data = json.load(f)
        xgb_metrics = xgb_data.get("metrics", {})

    print("\n" + "="*70)
    print("MODEL COMPARISON: LightGBM vs XGBoost")
    print("="*70)

    print(f"\n{'Metric':<25} {'LightGBM':>12} {'XGBoost':>12} {'Winner':>12}")
    print("-" * 70)

    metrics_to_compare = ["accuracy", "precision", "recall", "f1_score"]

    for metric in metrics_to_compare:
        lgb_val = lightgbm_metrics.get(metric, 0)
        xgb_val = xgb_metrics.get(metric, 0)
        winner = "LightGBM" if lgb_val > xgb_val else "XGBoost" if xgb_val > lgb_val else "Tie"
        print(f"{metric:<25} {lgb_val:>12.2%} {xgb_val:>12.2%} {winner:>12}")

    print("\n" + "="*70)

    # Interpretation
    print("\n💡 Interpretation:")
    if lightgbm_metrics["f1_score"] > xgb_metrics["f1_score"]:
        diff = (lightgbm_metrics["f1_score"] - xgb_metrics["f1_score"]) * 100
        print(f"   LightGBM outperforms XGBoost by {diff:.1f} percentage points (F1).")
    elif lightgbm_metrics["f1_score"] < xgb_metrics["f1_score"]:
        diff = (xgb_metrics["f1_score"] - lightgbm_metrics["f1_score"]) * 100
        print(f"   XGBoost outperforms LightGBM by {diff:.1f} percentage points (F1).")
    else:
        print("   Both models perform identically on this dataset.")

    print(f"\n⏱️  Training Time:")
    print(f"   LightGBM: {training_time:.2f} seconds")
    print("   (XGBoost training time not tracked in this version)")

def save_model_artifacts(
    model,
    feature_names: List[str],
    metrics: Dict[str, Any],
    feature_importance: pd.DataFrame,
    training_time: float,
    output_dir: str = "ml/rca-models/artifacts"
):
    """
    Save model, feature names, metrics, and importance scores.
    """
    output_path = Path(output_dir)
    output_path.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    # Save model
    model_path = output_path / f"lightgbm_model_{timestamp}.pkl"
    with open(model_path, 'wb') as f:
        pickle.dump(model, f)
    print(f"\n💾 Saved model to: {model_path}")

    # Save feature names
    features_path = output_path / f"feature_names_lightgbm_{timestamp}.json"
    with open(features_path, 'w') as f:
        json.dump(feature_names, f, indent=2)
    print(f"💾 Saved feature names to: {features_path}")

    # Save metrics
    metrics_path = output_path / f"metrics_lightgbm_{timestamp}.json"
    with open(metrics_path, 'w') as f:
        json.dump({
            "model": "lightgbm",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "hyperparameters": LIGHTGBM_PARAMS,
            "training_time_seconds": training_time,
            "metrics": metrics,
        }, f, indent=2)
    print(f"💾 Saved metrics to: {metrics_path}")

    # Save feature importance
    importance_path = output_path / f"feature_importance_lightgbm_{timestamp}.csv"
    feature_importance.to_csv(importance_path, index=False)
    print(f"💾 Saved feature importance to: {importance_path}")

    # Also save as "latest" for easy loading
    latest_model_path = output_path / "lightgbm_model_latest.pkl"
    with open(latest_model_path, 'wb') as f:
        pickle.dump(model, f)

    latest_features_path = output_path / "feature_names_lightgbm_latest.json"
    with open(latest_features_path, 'w') as f:
        json.dump(feature_names, f, indent=2)

    latest_metrics_path = output_path / "metrics_lightgbm_latest.json"
    with open(latest_metrics_path, 'w') as f:
        json.dump({
            "model": "lightgbm",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "hyperparameters": LIGHTGBM_PARAMS,
            "training_time_seconds": training_time,
            "metrics": metrics,
        }, f, indent=2)

    print(f"\n✅ Model artifacts saved. Latest model at: {latest_model_path}")

def main():
    """
    Main training pipeline.
    """
    print("\n" + "="*70)
    print("LightGBM Root Cause Analysis Model Training")
    print("="*70 + "\n")

    # 1. Load data
    data_path = "ml/rca-models/data/labeled_incidents.csv"
    df = load_training_data(data_path)

    # 2. Prepare features
    X, y = prepare_features(df)

    # 3. Train/test split (80/20, same random_state as XGBoost for fair comparison)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42, stratify=y
    )

    print(f"\n📂 Data split:")
    print(f"   Training set:   {len(X_train)} samples ({y_train.sum()} positive)")
    print(f"   Test set:       {len(X_test)} samples ({y_test.sum()} positive)")

    # 4. Train model
    model, training_time = train_lightgbm_model(X_train, y_train, X_test, y_test)

    # 5. Evaluate
    metrics = evaluate_model(model, X_test, y_test)

    # 6. Feature importance
    feature_importance = get_feature_importance(model, FEATURE_COLUMNS)

    # 7. Compare with XGBoost (if available)
    compare_with_xgboost(metrics, training_time)

    # 8. Save artifacts
    save_model_artifacts(model, FEATURE_COLUMNS, metrics, feature_importance, training_time)

    print("\n✅ Training pipeline complete!")
    print("\nNext steps:")
    print("  1. Compare LightGBM vs XGBoost feature importance")
    print("  2. Choose the best model based on F1 score")
    print("  3. Deploy to backend/rootcause-engine")
    print("  4. Test on live incidents")

if __name__ == "__main__":
    main()
