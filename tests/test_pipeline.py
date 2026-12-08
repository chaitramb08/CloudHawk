"""End-to-end tests of the whole pipeline using FastAPI's TestClient (mock cloud)."""
import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["CLOUDHAWK_DB"] = os.path.join(_tmp, "test.db")
os.environ["CLOUDHAWK_MODEL"] = os.path.join(_tmp, "model.joblib")
os.environ["CLOUDHAWK_MOCK_DELAY"] = "0"
os.environ["CLOUDHAWK_COOLDOWN"] = "0"

import pytest
from datetime import datetime
from fastapi.testclient import TestClient

from common import config
from backend.main import app
from ml_engine import preprocessing as pp

NORMAL = pp.generate_normal_data(400, seed=5).clip(upper=70)


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def post_normal(client, iid, i):
    r = NORMAL.iloc[i % len(NORMAL)]
    body = {"instance_id": iid, "cpu_usage": min(r["cpu_usage"], 60), "memory_usage": min(r["memory_usage"], 80),
            "disk_usage": min(r["disk_usage"], 80), "network_latency": min(r["network_latency"], 60),
            "timestamp": datetime.now().isoformat(), "source": "sample"}
    return client.post("/metrics", json=body).json()


def run_until_done(client, iid, max_steps=40):
    for i in range(max_steps):
        post_normal(client, iid, i)
        incs = [x for x in client.get("/incidents").json() if x["instance_id"] == iid]
        if incs and incs[0]["status"] in ("resolved", "failed", "alert_only", "awaiting_approval"):
            return incs[0]
    return incs[0] if incs else None


def test_normal_operation_no_incident(client):
    for i in range(30):
        post_normal(client, "t_normal", i)
    assert [x for x in client.get("/incidents").json() if x["instance_id"] == "t_normal"] == []


def test_rejects_invalid_metric(client):
    r = client.post("/metrics", json={"instance_id": "x", "cpu_usage": 150, "memory_usage": 1,
                                       "disk_usage": 1, "network_latency": 1, "timestamp": "2026-01-01T00:00:00"})
    assert r.status_code == 422


@pytest.mark.parametrize("scenario,cause,action", [
    ("cpu_overload", "CPU overload", "scale_out"),
    ("memory_pressure", "Memory pressure", "restart_service"),
    ("service_crash", "Application service crash (unresponsive)", "restart_service"),
    ("network_latency", "Network latency / congestion", "reroute_traffic"),
    ("server_down", "Instance unreachable", "replace_instance"),
])
def test_scenario_detected_healed_verified(client, scenario, cause, action):
    iid = f"t_{scenario}"
    for i in range(10):
        post_normal(client, iid, i)
    assert client.post(f"/simulate/{scenario}", params={"instance_id": iid}).status_code == 200
    inc = run_until_done(client, iid)
    assert inc is not None, "no incident opened"
    assert inc["cause"] == cause
    assert inc["action"] == action
    assert inc["status"] == "resolved", inc
    assert inc["mttr_seconds"] is not None and inc["detection_seconds"] is not None


def test_disk_full_is_alert_only_then_clears(client):
    iid = "t_disk"
    for i in range(10):
        post_normal(client, iid, i)
    client.post("/simulate/disk_full", params={"instance_id": iid})
    inc = run_until_done(client, iid)
    assert inc["action"] == "alert_only" and inc["status"] == "alert_only"
    client.post("/simulate/clear", params={"instance_id": iid})
    for i in range(6):
        post_normal(client, iid, i)
    inc = [x for x in client.get("/incidents").json() if x["instance_id"] == iid][0]
    assert inc["status"] == "resolved"


def test_persistent_fault_escalates_to_replace(client):
    iid = "t_persist"
    for i in range(10):
        post_normal(client, iid, i)
    client.post("/simulate/persistent_crash", params={"instance_id": iid})
    for i in range(60):
        post_normal(client, iid, i)
    incs = sorted([x for x in client.get("/incidents").json() if x["instance_id"] == iid], key=lambda x: x["id"])
    assert incs[0]["action"] == "restart_service" and incs[0]["status"] == "failed"
    assert incs[1]["action"] == "replace_instance" and incs[1]["status"] == "resolved"


def test_replace_needs_approval_when_auto_off(client, monkeypatch):
    monkeypatch.setattr(config, "AUTO_APPROVE_REPLACE", False)
    iid = "t_approval"
    for i in range(10):
        post_normal(client, iid, i)
    client.post("/simulate/server_down", params={"instance_id": iid})
    inc = run_until_done(client, iid)
    assert inc["status"] == "awaiting_approval"
    assert client.get("/actions").json() == [] or all(a["instance_id"] != iid for a in client.get("/actions").json())
    client.post(f"/incidents/{inc['id']}/approve")
    inc = run_until_done(client, iid)
    for i in range(10):
        post_normal(client, iid, i)
    inc = [x for x in client.get("/incidents").json() if x["instance_id"] == iid][0]
    assert inc["status"] == "resolved"


def test_cooldown_blocks_repeat_actions(client, monkeypatch):
    monkeypatch.setattr(config, "COOLDOWN_SECONDS", 3600)
    iid = "t_cooldown"
    for i in range(10):
        post_normal(client, iid, i)
    client.post("/simulate/cpu_overload", params={"instance_id": iid})
    run_until_done(client, iid)            # first action runs, fault fixed, resolved
    for i in range(5):
        post_normal(client, iid, i)
    client.post("/simulate/cpu_overload", params={"instance_id": iid})
    for i in range(6):
        post_normal(client, iid, i)
    incs = sorted([x for x in client.get("/incidents").json() if x["instance_id"] == iid], key=lambda x: x["id"])
    assert incs[-1]["status"] == "blocked" and "Cooldown" in incs[-1]["detail"]


def test_summary_and_endpoints(client):
    s = client.get("/summary").json()
    assert s["total_instances"] >= 5 and 0 <= s["availability_pct"] <= 100
    assert client.get("/instances").status_code == 200
    assert client.get("/instances/t_normal/metrics").json()
    assert client.get("/instances/t_normal/predictions").json()
    assert client.get("/settings").json()["cloud_mode"] == "mock"
