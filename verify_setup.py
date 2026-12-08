"""Check libraries, shared schema, and a live psutil reading."""
import importlib, os
pk = [("fastapi","fastapi"),("uvicorn","uvicorn"),("pydantic","pydantic"),("psutil","psutil"),("pandas","pandas"),
      ("numpy","numpy"),("sklearn","scikit-learn"),("joblib","joblib"),("plotly","plotly"),("streamlit","streamlit"),
      ("boto3","boto3"),("requests","requests")]
ok = True
for mod, name in pk:
    try:
        m = importlib.import_module(mod); print(f"[OK]   {name:<14} {getattr(m,'__version__','')}")
    except ImportError:
        print(f"[FAIL] {name:<14} NOT INSTALLED"); ok = False
from monitoring.metrics import collect_metrics
m = collect_metrics("local_server")
print(f"\nLive reading: CPU {m.cpu_usage}%  RAM {m.memory_usage}%  Disk {m.disk_usage}%")
from ml_engine import anomaly_model
m = m.model_copy(update={"network_latency": 10.0})  # backend not running yet, so ignore latency here
p = anomaly_model.predict(m); print(f"Model OK -> {p.risk_level.value}, score {p.anomaly_score:.3f}")
print("\nSTATUS:", "ALL GOOD" if ok else "PROBLEMS FOUND")
