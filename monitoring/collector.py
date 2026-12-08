"""
Monitoring agent: collects real metrics with psutil and POSTs them to the backend.
Run on your PC (source=local) or on an EC2 instance (use --source ec2).

    python -m monitoring.collector --instance-id local_server
"""
import argparse
import time

import requests

from common import config
from common.schemas import DataSource
from monitoring.metrics import collect_metrics


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--instance-id", default="local_server")
    p.add_argument("--interval", type=float, default=2.0, help="seconds between readings")
    p.add_argument("--backend", default=config.BACKEND_URL)
    p.add_argument("--source", default="local", choices=["local", "ec2"])
    p.add_argument("--latency-target", default="127.0.0.1:8000",
                   help="host:port to time (e.g. your EC2 public IP:22)")
    a = p.parse_args()
    host, port = a.latency_target.rsplit(":", 1)
    print(f"CloudHawk collector -> {a.backend}  instance={a.instance_id}  source={a.source}")
    while True:
        try:
            m = collect_metrics(a.instance_id, (host, int(port)), DataSource(a.source))
            r = requests.post(f"{a.backend}/metrics", data=m.model_dump_json(),
                              headers={"Content-Type": "application/json"}, timeout=5)
            r.raise_for_status()
            pred = r.json()["prediction"]
            print(f"{m.timestamp:%H:%M:%S} cpu={m.cpu_usage:5.1f} ram={m.memory_usage:5.1f} "
                  f"disk={m.disk_usage:5.1f} lat={m.network_latency:7.1f}ms "
                  f"-> {pred['risk_level']} (score {pred['anomaly_score']:.3f})")
        except requests.RequestException as e:
            print(f"[backend not reachable, retrying] {e.__class__.__name__}")
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
