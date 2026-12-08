"""
Isolation Forest anomaly detection + risk classification + probable cause.

What each output means:
  is_anomaly     : Isolation Forest says this reading is unlike the normal training data.
  anomaly_score  : percentile rank of the forest's score vs. normal training data (0..1).
                   NOT a probability of failure.
  abnormal_metrics: which individual metrics exceed their normal 99th percentile.
  risk_level     : Healthy (not anomalous) / Warning / Critical (anomalous AND severe).
  probable_cause : heuristic labelling on top of the ML flag (documented, not learned).
"""
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from common import config
from common.schemas import Metric, Prediction, RiskLevel
from ml_engine import preprocessing as pp

CAUSE_CPU = "CPU overload"
CAUSE_MEM = "Memory pressure"
CAUSE_NET = "Network latency / congestion"
CAUSE_DISK = "Disk space exhaustion"
CAUSE_CRASH = "Application service crash (unresponsive)"
CAUSE_DOWN = "Instance unreachable"
CAUSE_COMBO = "Unusual combination of metrics"

CRITICAL_SEVERITY = 0.5   # how far past the normal p99 counts as severe
_bundle: Optional[dict] = None


def train(df: Optional[pd.DataFrame] = None, save: bool = True, source_note: str = "sample (synthetic)",
          contamination: float = 0.02) -> dict:
    df = pp.clean(df if df is not None else pp.generate_normal_data())
    base = pp.to_base_features(df)
    p50, p99 = base.quantile(0.50).to_dict(), base.quantile(0.99).to_dict()
    X = pp.add_peak_excess(base, p50, p99)
    iso = IsolationForest(n_estimators=300, contamination=contamination, random_state=42).fit(X)
    bundle = {
        "model": iso,
        "train_raw": np.sort(-iso.score_samples(X)),   # higher = more abnormal
        "p50": p50,
        "p99": p99,
        "n_train": len(X),
        "source_note": source_note,
    }
    if save:
        Path(config.MODEL_PATH).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, config.MODEL_PATH)
    global _bundle
    _bundle = bundle
    return bundle


def load() -> dict:
    global _bundle
    if _bundle is None:
        p = Path(config.MODEL_PATH)
        _bundle = joblib.load(p) if p.exists() else train()
    return _bundle


def _explain(m: Metric, abnormal: list, sev: dict) -> str:
    if m.network_latency >= 5000:
        return CAUSE_DOWN
    if "network_latency" in abnormal and m.cpu_usage < 5:
        return CAUSE_CRASH
    for name, cause in [("memory_usage", CAUSE_MEM), ("cpu_usage", CAUSE_CPU),
                        ("disk_usage", CAUSE_DISK), ("network_latency", CAUSE_NET)]:
        if name in abnormal:
            return cause
    return CAUSE_COMBO


def predict(m: Metric) -> Prediction:
    b = load()
    raw = pd.DataFrame([{"cpu_usage": m.cpu_usage, "memory_usage": m.memory_usage,
                         "disk_usage": m.disk_usage, "network_latency": m.network_latency}])
    base = pp.to_base_features(raw)
    X = pp.add_peak_excess(base, b["p50"], b["p99"])
    score_raw = float(-b["model"].score_samples(X)[0])
    rank = float(np.searchsorted(b["train_raw"], score_raw) / len(b["train_raw"]))
    is_anom = bool(b["model"].predict(X)[0] == -1)

    abnormal, sev = [], {}
    if is_anom:
        for f in pp.MODEL_FEATURES:
            v, p99, p50 = float(base[f].iloc[0]), b["p99"][f], b["p50"][f]
            if v > p99:
                name = pp.FEATURE_TO_METRIC.get(f, f)
                abnormal.append(name)
                sev[name] = (v - p99) / max(p99 - p50, 1e-6)

    if not is_anom:
        risk, cause = RiskLevel.HEALTHY, "none"
    else:
        cause = _explain(m, abnormal, sev)
        severe = len(abnormal) >= 2 or any(s >= CRITICAL_SEVERITY for s in sev.values()) \
            or cause in (CAUSE_CRASH, CAUSE_DOWN)
        risk = RiskLevel.CRITICAL if severe else RiskLevel.WARNING

    return Prediction(instance_id=m.instance_id, timestamp=m.timestamp, is_anomaly=is_anom,
                      anomaly_score=min(max(rank, 0.0), 1.0), risk_level=risk,
                      abnormal_metrics=abnormal, probable_cause=cause)
