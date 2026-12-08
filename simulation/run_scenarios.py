"""
Phase 7 test runner. For each scenario it uses a fresh SAMPLE instance, injects the fault,
streams readings, and records what CloudHawk did. Backend must be running.

    python -m simulation.run_scenarios
Output: table on screen + data/scenario_results.csv
"""
import argparse
import random
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import requests

from common import config
from simulation.failure_simulator import SCENARIOS

ORDER = ["normal", "cpu_overload", "memory_pressure", "service_crash", "network_latency", "server_down",
         "persistent_crash"]


def normal_body(iid):
    return {"instance_id": iid, "cpu_usage": min(max(random.gauss(28, 8), 2), 60),
            "memory_usage": min(max(random.gauss(55, 6), 25), 80), "disk_usage": 50.0,
            "network_latency": max(1.0, random.lognormvariate(2.4, 0.4)),
            "timestamp": datetime.now().replace(microsecond=0).isoformat(), "source": "sample"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default=config.BACKEND_URL)
    ap.add_argument("--interval", type=float, default=0.5)
    ap.add_argument("--timeout", type=float, default=90)
    a = ap.parse_args()
    run_id = datetime.now().strftime("%H%M%S")
    rows = []
    for sc in ORDER:
        iid = f"scn_{sc}_{run_id}"
        for _ in range(12):                                   # warm-up: healthy readings
            requests.post(f"{a.backend}/metrics", json=normal_body(iid), timeout=5)
            time.sleep(a.interval / 2)
        r0 = requests.post(f"{a.backend}/metrics", json=normal_body(iid), timeout=5).json()["prediction"]
        initial = r0["risk_level"]
        if sc != "normal":
            requests.post(f"{a.backend}/simulate/{sc}", params={"instance_id": iid}, timeout=5)
        t0 = time.time()
        first_pred = None
        inc = None
        while time.time() - t0 < (15 if sc == "normal" else a.timeout):
            res = requests.post(f"{a.backend}/metrics", json=normal_body(iid), timeout=5).json()
            p = res["prediction"]
            if first_pred is None and p["risk_level"] != "Healthy":
                first_pred = p
            incs = [i for i in requests.get(f"{a.backend}/incidents", timeout=5).json() if i["instance_id"] == iid]
            if incs and incs[0]["status"] in ("resolved", "failed"):
                inc = incs[0]
                # persistent_crash: wait for the escalation incident too
                if sc == "persistent_crash" and len(incs) < 2:
                    inc = None
                else:
                    inc = incs[0]
                    break
            time.sleep(a.interval)
        incs = sorted([i for i in requests.get(f"{a.backend}/incidents", timeout=5).json() if i["instance_id"] == iid],
                      key=lambda i: i["id"])
        last = incs[-1] if incs else None
        rows.append({
            "scenario": sc, "initial_status": initial,
            "detected_cause": (first_pred or {}).get("probable_cause", "none"),
            "predicted_risk": (first_pred or {}).get("risk_level", "Healthy"),
            "anomaly_score": round((first_pred or {}).get("anomaly_score", 0), 3),
            "actions": " -> ".join(i["action"] for i in incs) or "none",
            "result": last["status"] if last else "no incident",
            "detect_s": incs[0]["detection_seconds"] if incs else None,
            "mttr_s": last["mttr_seconds"] if last else None,
        })
        print(f"done: {sc:<18} -> {rows[-1]['actions']:<45} {rows[-1]['result']}")
    df = pd.DataFrame(rows)
    Path("data").mkdir(exist_ok=True)
    df.to_csv("data/scenario_results.csv", index=False)
    print("\n" + df.to_string(index=False))
    print("\nSaved data/scenario_results.csv   (all instances here are SAMPLE baselines + simulated faults)")


if __name__ == "__main__":
    main()
