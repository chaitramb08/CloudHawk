"""
Data preparation for the anomaly model.

IMPORTANT: generate_* functions create SAMPLE data (synthetic). They exist so the
project runs before you have weeks of real metrics. For a real evaluation, retrain on
metrics collected from your own servers (see ml_engine/retrain_from_db.py).
"""
import numpy as np
import pandas as pd

RAW_FEATURES = ["cpu_usage", "memory_usage", "disk_usage", "network_latency"]
MODEL_FEATURES = ["cpu_usage", "memory_usage", "disk_usage", "latency_log"]
FEATURE_TO_METRIC = {"latency_log": "network_latency"}


def generate_normal_data(n: int = 5000, seed: int = 42) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    return pd.DataFrame({
        "cpu_usage": np.clip(rng.normal(28, 16, n), 0, 75),
        "memory_usage": np.clip(rng.normal(52, 20, n), 5, 92),
        "disk_usage": np.clip(rng.normal(50, 13, n), 8, 80),
        "network_latency": np.clip(rng.lognormal(2.5, 0.9, n), 1, None),
    })


def generate_abnormal_data(n_per_type: int = 100, seed: int = 7) -> pd.DataFrame:
    """Labelled abnormal samples (sample data; ranges are our assumptions)."""
    rng = np.random.default_rng(seed)
    base = generate_normal_data(n_per_type * 6, seed + 1)
    rows = []
    for i, kind in enumerate(["cpu_overload", "memory_pressure", "service_crash",
                              "network_latency", "server_down", "disk_full"]):
        b = base.iloc[i * n_per_type:(i + 1) * n_per_type].copy()
        if kind == "cpu_overload":
            b["cpu_usage"] = rng.uniform(90, 100, n_per_type)
            b["network_latency"] = rng.uniform(250, 600, n_per_type)
        elif kind == "memory_pressure":
            b["memory_usage"] = rng.uniform(95, 99.5, n_per_type)
            b["network_latency"] = rng.uniform(250, 500, n_per_type)
        elif kind == "service_crash":
            b["cpu_usage"] = rng.uniform(0.5, 3, n_per_type)
            b["network_latency"] = rng.uniform(2500, 4000, n_per_type)
        elif kind == "network_latency":
            b["network_latency"] = rng.uniform(600, 1500, n_per_type)
        elif kind == "server_down":
            b["cpu_usage"] = 0.0
            b["memory_usage"] = 0.0
            b["network_latency"] = 10000.0
        else:
            b["disk_usage"] = rng.uniform(98, 99.8, n_per_type)
        b["scenario"] = kind
        rows.append(b)
    out = pd.concat(rows, ignore_index=True)
    out["label"] = 1
    return out


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """Drop missing/duplicate rows and clip values to valid ranges."""
    df = df.dropna(subset=RAW_FEATURES).drop_duplicates().copy()
    for c in ["cpu_usage", "memory_usage", "disk_usage"]:
        df[c] = df[c].clip(0, 100)
    df["network_latency"] = df["network_latency"].clip(lower=1)
    return df


def to_base_features(df: pd.DataFrame) -> pd.DataFrame:
    """Latency is heavily skewed, so the model sees log(1 + latency)."""
    out = df[["cpu_usage", "memory_usage", "disk_usage"]].copy()
    out["latency_log"] = np.log1p(df["network_latency"].clip(lower=1))
    return out[MODEL_FEATURES]


def add_peak_excess(base: pd.DataFrame, p50: dict, p99: dict) -> pd.DataFrame:
    """
    Extra feature: how far the WORST metric is beyond its normal range
    ((x - median) / (p99 - median), max over metrics). Isolation Forest alone is weak
    when only ONE metric is extreme; this feature makes such cases easy to isolate.
    """
    ex = pd.DataFrame({f: (base[f] - p50[f]) / max(p99[f] - p50[f], 1e-6) for f in MODEL_FEATURES})
    out = base.copy()
    out["peak_excess"] = ex.max(axis=1)
    return out
