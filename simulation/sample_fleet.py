"""
SAMPLE fleet: posts synthetic 'normal' metrics for server_02..server_N so the dashboard
shows several instances. These are NOT real servers - source is labelled "sample".

    python -m simulation.sample_fleet --count 2
"""
import argparse
import random
import time
from datetime import datetime

import requests

from common import config


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--count", type=int, default=2)
    p.add_argument("--interval", type=float, default=2.0)
    p.add_argument("--backend", default=config.BACKEND_URL)
    a = p.parse_args()
    base = {f"server_{i+2:02d}": (random.uniform(18, 40), random.uniform(45, 70), random.uniform(35, 65))
            for i in range(a.count)}
    print(f"Sample fleet {list(base)} -> {a.backend}")
    while True:
        for sid, (c, m, d) in base.items():
            body = {"instance_id": sid,
                    "cpu_usage": min(max(random.gauss(c, 4), 1), 70),
                    "memory_usage": min(max(random.gauss(m, 2), 20), 85),
                    "disk_usage": d,
                    "network_latency": max(1.0, random.lognormvariate(2.5, 0.5)),
                    "timestamp": datetime.now().replace(microsecond=0).isoformat(),
                    "source": "sample"}
            try:
                requests.post(f"{a.backend}/metrics", json=body, timeout=5)
            except requests.RequestException:
                print("[backend not reachable]")
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
