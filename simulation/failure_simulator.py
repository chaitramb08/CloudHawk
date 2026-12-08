"""
Failure simulation. A "fault" is an overlay applied to incoming metrics by the backend:
the baseline stays real (or sample), the failure is injected on top, and the metric is
labelled source="simulated".  Nothing on your PC is actually broken.

CLI (backend must be running):
    python -m simulation.failure_simulator --scenario cpu_overload --instance local_server
    python -m simulation.failure_simulator --clear --instance local_server
"""
import argparse
import random

import requests

from common import config
from common.schemas import DataSource, Metric

SCENARIOS = {
    "cpu_overload":    "CPU overload (CPU ~95%, slow responses)",
    "memory_pressure": "Memory pressure (RAM ~97%, slow responses)",
    "service_crash":   "Application service crash (CPU idle, requests time out)",
    "network_latency": "Network latency spike (600-1500 ms)",
    "server_down":     "Server unavailable (no response)",
    "disk_full":       "Disk almost full (alert only, no safe auto-fix)",
    "persistent_crash": "Stubborn crash (restart does NOT fix it, replace does)",
}

# Which recovery actions genuinely remove each simulated fault.
FIXED_BY = {
    "cpu_overload": {"scale_out", "replace_instance"},
    "memory_pressure": {"restart_service", "replace_instance"},
    "service_crash": {"restart_service", "replace_instance"},
    "network_latency": {"reroute_traffic", "replace_instance"},
    "server_down": {"replace_instance"},
    "disk_full": set(),
    "persistent_crash": {"replace_instance"},
}


def apply_scenario(m: Metric, scenario: str) -> Metric:
    u = random.uniform
    d = m.model_dump()
    if scenario == "cpu_overload":
        d.update(cpu_usage=u(93, 99), network_latency=max(m.network_latency, u(250, 600)),
                 memory_usage=min(99, m.memory_usage + 8))
    elif scenario == "memory_pressure":
        d.update(memory_usage=u(96, 99.5), cpu_usage=max(m.cpu_usage, u(40, 58)),
                 network_latency=max(m.network_latency, u(250, 500)))
    elif scenario in ("service_crash", "persistent_crash"):
        d.update(cpu_usage=u(0.5, 3), network_latency=u(2500, 4000))
    elif scenario == "network_latency":
        d.update(network_latency=u(600, 1500))
    elif scenario == "server_down":
        d.update(cpu_usage=0.0, memory_usage=0.0, network_latency=10000.0)
    elif scenario == "disk_full":
        d.update(disk_usage=u(98, 99.8))
    d["source"] = DataSource.SIMULATED
    return Metric(**d)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenario", choices=list(SCENARIOS))
    p.add_argument("--instance", default="local_server")
    p.add_argument("--clear", action="store_true")
    p.add_argument("--backend", default=config.BACKEND_URL)
    a = p.parse_args()
    if a.clear:
        r = requests.post(f"{a.backend}/simulate/clear", params={"instance_id": a.instance})
    elif a.scenario:
        r = requests.post(f"{a.backend}/simulate/{a.scenario}", params={"instance_id": a.instance})
    else:
        p.error("give --scenario NAME or --clear")
    print(r.status_code, r.json())


if __name__ == "__main__":
    main()
