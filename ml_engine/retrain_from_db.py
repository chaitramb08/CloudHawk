"""
Retrain the model on REAL metrics your collectors stored (run after the system has
observed normal operation for a while). Uses only non-simulated, non-sample rows.

    python -m ml_engine.retrain_from_db
"""
import sqlite3

import pandas as pd

from common import config
from ml_engine import anomaly_model, preprocessing as pp

con = sqlite3.connect(config.DB_PATH)
df = pd.read_sql_query(
    "SELECT cpu AS cpu_usage, mem AS memory_usage, disk AS disk_usage, latency AS network_latency "
    "FROM metrics WHERE source IN ('local','ec2')", con)
print(f"Real rows available: {len(df)}")
if len(df) < 500:
    raise SystemExit("Need at least ~500 real readings of NORMAL operation. Keep the collector running longer.")
anomaly_model.train(pp.clean(df), source_note=f"real metrics ({len(df)} rows)")
print("Model retrained on real data and saved to", config.MODEL_PATH)
