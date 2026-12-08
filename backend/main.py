"""
CloudHawk backend (FastAPI).   Run:  uvicorn backend.main:app --port 8000
Pipeline per metric:  receive -> (apply simulated fault) -> store -> ML predict -> decision
                      -> policy check -> heal -> verify -> log.
"""
import threading
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Dict

from fastapi import FastAPI, HTTPException

from common import config
from common.schemas import Metric, RiskLevel
from ml_engine import anomaly_model
from simulation.failure_simulator import FIXED_BY, SCENARIOS, apply_scenario
from backend import decision_engine, healing, incident_logs as db

@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    anomaly_model.load()
    yield


app = FastAPI(title="CloudHawk", version="1.0", lifespan=lifespan)
LOCK = threading.RLock()
FAULTS: Dict[str, dict] = {}     # instance_id -> {"scenario", "started_at"}
STATE: Dict[str, dict] = {}      # per-instance runtime state


def _st(iid):
    return STATE.setdefault(iid, {"consec": 0, "active": None, "clear_count": 0,
                                  "verify": None, "verify_ok": 0, "verify_seen": 0})


def _secs(a: str, b: str):
    return round((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds(), 1)


def _attempt(inc_id: int):
    """Policy check -> execute -> move incident into verification."""
    inc = db.get_incident(inc_id)
    iid, action = inc["instance_id"], inc["action"]
    st = _st(iid)
    if action == "alert_only":
        db.update_incident(inc_id, status="alert_only",
                           detail="No safe automatic action for this cause - operator attention needed.")
        return
    verdict, reason = decision_engine.check_policy(iid, action, bool(inc["approved"]))
    if verdict == "needs_approval":
        db.update_incident(inc_id, status="awaiting_approval", detail=reason)
        return
    if verdict == "blocked":
        db.update_incident(inc_id, status="blocked", detail=reason)
        return
    ok, detail = healing.execute(action, iid)
    db.log_action(iid, inc_id, action, ok, detail)
    if not ok:
        db.update_incident(inc_id, status="failed", detail=detail)
        st["active"] = None
        return
    fault = FAULTS.get(iid)
    if fault and action in FIXED_BY.get(fault["scenario"], set()):
        FAULTS.pop(iid, None)                 # the simulated fault really is fixed by this action
    db.update_incident(inc_id, status="verifying", executed_at=db.now(), detail=detail)
    st.update(active=None, verify=inc_id, verify_ok=0, verify_seen=0, consec=0)


def _handle(m: Metric, pred, fault):
    st = _st(m.instance_id)
    critical = pred.risk_level == RiskLevel.CRITICAL

    if st["verify"]:                                       # --- recovery verification
        inc_id = st["verify"]
        st["verify_seen"] += 1
        st["verify_ok"] = 0 if critical else st["verify_ok"] + 1
        if st["verify_ok"] >= config.VERIFY_OK_NEEDED:
            inc = db.get_incident(inc_id)
            t = db.now()
            db.update_incident(inc_id, status="resolved", resolved_at=t,
                               recovery_seconds=_secs(inc["executed_at"], t),
                               mttr_seconds=_secs(inc["fault_started_at"] or inc["opened_at"], t),
                               detail=(inc["detail"] or "") + " | VERIFIED: metrics back to normal.")
            st["verify"] = None
        elif st["verify_seen"] >= config.VERIFY_MAX_READINGS:
            inc = db.get_incident(inc_id)
            db.update_incident(inc_id, status="failed", resolved_at=db.now(),
                               detail=(inc["detail"] or "") + " | VERIFICATION FAILED: still critical after action.")
            st["verify"] = None
        return inc_id

    if st["active"]:                                       # --- incident waiting / blocked / alert-only
        inc_id = st["active"]
        if critical:
            st["clear_count"] = 0
            if db.get_incident(inc_id)["status"] == "blocked":
                _attempt(inc_id)                           # retry once cooldown has passed
        else:
            st["clear_count"] += 1
            if st["clear_count"] >= 3:
                inc = db.get_incident(inc_id)
                db.update_incident(inc_id, status="resolved", resolved_at=db.now(),
                                   detail=(inc["detail"] or "") + " | Cleared without automated action.")
                st["active"] = None
        return inc_id

    if critical:                                           # --- possibly open a new incident
        st["consec"] += 1
        if st["consec"] >= config.CONSECUTIVE_CRITICAL:
            action = decision_engine.choose_action(pred.probable_cause, m.instance_id)
            inc_id = db.create_incident(
                m.instance_id, fault["started_at"] if fault else None, fault["scenario"] if fault else None,
                pred.probable_cause, pred.risk_level.value, pred.anomaly_score, pred.abnormal_metrics, action)
            st.update(active=inc_id, clear_count=0)
            _attempt(inc_id)
            return inc_id
    else:
        st["consec"] = 0
    return None


@app.post("/metrics")
def receive_metric(metric: Metric):
    with LOCK:
        fault = FAULTS.get(metric.instance_id)
        if fault:
            metric = apply_scenario(metric, fault["scenario"])
        db.save_metric(metric)
        pred = anomaly_model.predict(metric)
        db.save_prediction(pred)
        inc_id = _handle(metric, pred, fault)
    return {"prediction": pred.model_dump(mode="json"), "incident_id": inc_id}


@app.get("/instances")
def instances():
    out = []
    for r in db.latest_per_instance():
        timestamp = datetime.fromisoformat(r["ts"])
        current_time = datetime.now(timestamp.tzinfo) if timestamp.tzinfo else datetime.now()
        age = (current_time - timestamp).total_seconds()
        pred = r["prediction"]
        status = "Unreachable" if age > config.STALE_SECONDS else (pred["risk"] if pred else "Unknown")
        out.append({**r, "age_seconds": round(age, 1), "status": status,
                    "fault": FAULTS.get(r["instance_id"]),
                    "cloud": healing.fleet_state().get(r["instance_id"])})
    return out


@app.get("/instances/{instance_id}/metrics")
def metrics_history(instance_id: str, limit: int = 150):
    return db.metric_history(instance_id, limit)


@app.get("/instances/{instance_id}/predictions")
def predictions_history(instance_id: str, limit: int = 150):
    return db.prediction_history(instance_id, limit)


@app.get("/incidents")
def incidents(limit: int = 100):
    return db.list_incidents(limit)


@app.get("/actions")
def actions(limit: int = 100):
    return db.list_actions(limit)


@app.post("/incidents/{incident_id}/approve")
def approve(incident_id: int):
    with LOCK:
        inc = db.get_incident(incident_id)
        if not inc:
            raise HTTPException(404, "incident not found")
        if inc["status"] != "awaiting_approval":
            raise HTTPException(409, f"incident is '{inc['status']}', not awaiting approval")
        db.update_incident(incident_id, approved=1)
        _attempt(incident_id)
        return db.get_incident(incident_id)


@app.post("/simulate/clear")
def clear_fault(instance_id: str):
    with LOCK:
        FAULTS.pop(instance_id, None)
    return {"cleared": instance_id}


@app.post("/simulate/{scenario}")
def simulate(scenario: str, instance_id: str):
    if scenario not in SCENARIOS:
        raise HTTPException(404, f"unknown scenario. choose from {list(SCENARIOS)}")
    with LOCK:
        FAULTS[instance_id] = {"scenario": scenario, "started_at": db.now()}
    return {"injected": scenario, "instance_id": instance_id, "started_at": FAULTS[instance_id]["started_at"]}


@app.get("/faults")
def faults():
    return FAULTS


@app.get("/summary")
def summary():
    inst = instances()
    count = lambda s: sum(i["status"] == s for i in inst)
    order = ["Healthy", "Warning", "Critical", "Unreachable"]
    worst = max((i["status"] for i in inst), key=lambda s: order.index(s) if s in order else 0, default="Healthy")
    overall = {"Healthy": "Healthy", "Warning": "Warning"}.get(worst, "Critical") if inst else "No data"
    return {"total_instances": len(inst), "healthy": count("Healthy"), "warning": count("Warning"),
            "unhealthy": count("Critical") + count("Unreachable"),
            "active_incidents": db.active_incident_count(), "availability_pct": db.availability(),
            "overall_risk": overall, "recovery": db.recovery_stats()}


@app.get("/settings")
def settings():
    return {"cloud_mode": config.CLOUD_MODE, "aws_dry_run": config.AWS_DRY_RUN,
            "auto_approve_replace": config.AUTO_APPROVE_REPLACE, "cooldown_s": config.COOLDOWN_SECONDS,
            "max_actions_per_hour": config.MAX_ACTIONS_PER_HOUR,
            "consecutive_critical_needed": config.CONSECUTIVE_CRITICAL,
            "allowed_actions": sorted(config.ALLOWED_ACTIONS), "model_trained_on": anomaly_model.load()["source_note"]}


@app.get("/health")
def health():
    return {"status": "ok"}

