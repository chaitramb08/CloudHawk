"""
Evaluate the model. NOTE: the test data is SAMPLE (synthetic) with labels we defined,
so these numbers show the pipeline works - they are not proof of real-world accuracy.

    python -m ml_engine.model_testing
"""
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from sklearn.metrics import confusion_matrix, precision_score, recall_score, f1_score

from common.schemas import Metric
from ml_engine import anomaly_model, preprocessing as pp


def to_metric(row, i):
    return Metric(instance_id="eval", cpu_usage=row.cpu_usage, memory_usage=row.memory_usage,
                  disk_usage=row.disk_usage, network_latency=row.network_latency,
                  timestamp="2026-01-01T00:00:00", source="sample")


def main():
    anomaly_model.train()
    normal = pp.generate_normal_data(1000, seed=999)
    normal["label"], normal["scenario"] = 0, "normal"
    abn = pp.generate_abnormal_data(100, seed=123)
    test = pd.concat([normal, abn], ignore_index=True)

    preds = [anomaly_model.predict(to_metric(r, i)) for i, r in enumerate(test.itertuples())]
    test["pred"] = [int(p.is_anomaly) for p in preds]
    test["score"] = [p.anomaly_score for p in preds]
    test["risk"] = [p.risk_level.value for p in preds]
    test["cause"] = [p.probable_cause for p in preds]

    tn, fp, fn, tp = confusion_matrix(test.label, test.pred).ravel()
    print("=== Anomaly detection (SAMPLE data) ===")
    print(f"Precision: {precision_score(test.label, test.pred):.3f}")
    print(f"Recall   : {recall_score(test.label, test.pred):.3f}")
    print(f"F1       : {f1_score(test.label, test.pred):.3f}")
    print(f"False positive rate: {fp / (fp + tn):.3f}   (TP={tp} FP={fp} TN={tn} FN={fn})")
    print("\nRecall per scenario:")
    print(test[test.label == 1].groupby("scenario")["pred"].mean().round(3).to_string())
    print("\nRisk level counts by scenario:")
    print(pd.crosstab(test.scenario, test.risk).to_string())
    print("\nMost common probable cause per scenario:")
    print(test[test.label == 1].groupby("scenario")["cause"].agg(lambda s: s.value_counts().index[0]).to_string())

    fig = go.Figure()
    fig.add_histogram(x=test[test.label == 0].score, name="normal", opacity=0.7, nbinsx=40)
    fig.add_histogram(x=test[test.label == 1].score, name="abnormal", opacity=0.7, nbinsx=40)
    fig.update_layout(barmode="overlay", title="Anomaly score (percentile rank) - sample data",
                      xaxis_title="anomaly score", yaxis_title="count")
    out = Path("docs/anomaly_score_distribution.html")
    out.parent.mkdir(exist_ok=True)
    fig.write_html(out)
    print(f"\nGraph saved: {out}")


if __name__ == "__main__":
    main()
