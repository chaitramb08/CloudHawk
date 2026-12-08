"""SQLite storage: metrics, predictions, incidents and the recovery-action log."""
import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from common import config


def _con():
    Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(config.DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def init_db():
    with _con() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS metrics(id INTEGER PRIMARY KEY AUTOINCREMENT, instance_id TEXT, ts TEXT,
            cpu REAL, mem REAL, disk REAL, latency REAL, sent_kbps REAL, recv_kbps REAL, source TEXT);
        CREATE INDEX IF NOT EXISTS ix_m ON metrics(instance_id, id);
        CREATE TABLE IF NOT EXISTS predictions(id INTEGER PRIMARY KEY AUTOINCREMENT, instance_id TEXT, ts TEXT,
            is_anomaly INTEGER, score REAL, risk TEXT, abnormal TEXT, cause TEXT);
        CREATE INDEX IF NOT EXISTS ix_p ON predictions(instance_id, id);
        CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY AUTOINCREMENT, instance_id TEXT,
            opened_at TEXT, fault_started_at TEXT, fault_scenario TEXT, cause TEXT, risk TEXT, anomaly_score REAL,
            abnormal TEXT, action TEXT, status TEXT, approved INTEGER DEFAULT 0, executed_at TEXT,
            resolved_at TEXT, detection_seconds REAL, recovery_seconds REAL, mttr_seconds REAL, detail TEXT);
        CREATE TABLE IF NOT EXISTS actions_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, instance_id TEXT,
            incident_id INTEGER, action TEXT, ok INTEGER, detail TEXT);
        """)


def _rows(sql, p=()):
    with _con() as c:
        return [dict(r) for r in c.execute(sql, p).fetchall()]


def _exec(sql, p=()):
    with _con() as c:
        return c.execute(sql, p).lastrowid


# ---- metrics / predictions
def save_metric(m):
    _exec("INSERT INTO metrics(instance_id,ts,cpu,mem,disk,latency,sent_kbps,recv_kbps,source) VALUES(?,?,?,?,?,?,?,?,?)",
          (m.instance_id, m.timestamp.isoformat(), m.cpu_usage, m.memory_usage, m.disk_usage,
           m.network_latency, m.network_sent_kbps, m.network_recv_kbps, m.source.value))


def save_prediction(p):
    _exec("INSERT INTO predictions(instance_id,ts,is_anomaly,score,risk,abnormal,cause) VALUES(?,?,?,?,?,?,?)",
          (p.instance_id, p.timestamp.isoformat(), int(p.is_anomaly), p.anomaly_score,
           p.risk_level.value, json.dumps(p.abnormal_metrics), p.probable_cause))


def metric_history(instance_id, limit=150):
    return list(reversed(_rows("SELECT * FROM metrics WHERE instance_id=? ORDER BY id DESC LIMIT ?", (instance_id, limit))))


def prediction_history(instance_id, limit=150):
    rows = list(reversed(_rows("SELECT * FROM predictions WHERE instance_id=? ORDER BY id DESC LIMIT ?", (instance_id, limit))))
    for r in rows:
        r["abnormal"] = json.loads(r["abnormal"])
    return rows


def latest_per_instance():
    m = _rows("SELECT * FROM metrics WHERE id IN (SELECT MAX(id) FROM metrics GROUP BY instance_id)")
    p = {r["instance_id"]: r for r in _rows(
        "SELECT * FROM predictions WHERE id IN (SELECT MAX(id) FROM predictions GROUP BY instance_id)")}
    for r in m:
        pr = p.get(r["instance_id"])
        if pr:
            pr["abnormal"] = json.loads(pr["abnormal"])
        r["prediction"] = pr
    return m


def availability(last_n=300):
    rows = _rows("SELECT risk FROM predictions ORDER BY id DESC LIMIT ?", (last_n,))
    if not rows:
        return None
    return round(100 * sum(r["risk"] != "Critical" for r in rows) / len(rows), 2)


# ---- incidents
def create_incident(instance_id, fault_started_at, fault_scenario, cause, risk, score, abnormal, action):
    opened = now()
    detection = round((datetime.fromisoformat(opened) - datetime.fromisoformat(fault_started_at)).total_seconds(), 1) \
        if fault_started_at else None          # failure detection time (only known for injected faults)
    return _exec("""INSERT INTO incidents(instance_id,opened_at,fault_started_at,fault_scenario,cause,risk,
                    anomaly_score,abnormal,action,status,detection_seconds) VALUES(?,?,?,?,?,?,?,?,?,'open',?)""",
                 (instance_id, opened, fault_started_at, fault_scenario, cause, risk, score,
                  json.dumps(abnormal), action, detection))


def update_incident(inc_id, **fields):
    keys = ", ".join(f"{k}=?" for k in fields)
    _exec(f"UPDATE incidents SET {keys} WHERE id=?", (*fields.values(), inc_id))


def get_incident(inc_id):
    r = _rows("SELECT * FROM incidents WHERE id=?", (inc_id,))
    if r:
        r[0]["abnormal"] = json.loads(r[0]["abnormal"] or "[]")
    return r[0] if r else None


def list_incidents(limit=100):
    rows = _rows("SELECT * FROM incidents ORDER BY id DESC LIMIT ?", (limit,))
    for r in rows:
        r["abnormal"] = json.loads(r["abnormal"] or "[]")
    return rows


ACTIVE_STATUSES = ("open", "awaiting_approval", "verifying", "blocked", "alert_only")


def active_incident_count():
    q = ",".join("?" * len(ACTIVE_STATUSES))
    return _rows(f"SELECT COUNT(*) n FROM incidents WHERE status IN ({q})", ACTIVE_STATUSES)[0]["n"]


# ---- action log + safeguards
def log_action(instance_id, incident_id, action, ok, detail):
    _exec("INSERT INTO actions_log(ts,instance_id,incident_id,action,ok,detail) VALUES(?,?,?,?,?,?)",
          (now(), instance_id, incident_id, action, int(ok), detail))


def list_actions(limit=100):
    return _rows("SELECT * FROM actions_log ORDER BY id DESC LIMIT ?", (limit,))


def seconds_since_last_action(instance_id):
    r = _rows("SELECT ts FROM actions_log WHERE instance_id=? ORDER BY id DESC LIMIT 1", (instance_id,))
    if not r:
        return None
    return (datetime.now() - datetime.fromisoformat(r[0]["ts"])).total_seconds()


def actions_last_hour(instance_id):
    since = (datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds")
    return _rows("SELECT COUNT(*) n FROM actions_log WHERE instance_id=? AND ts>=?", (instance_id, since))[0]["n"]


def recent_failed_non_replace(instance_id, minutes=15):
    since = (datetime.now() - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    r = _rows("SELECT COUNT(*) n FROM incidents WHERE instance_id=? AND status='failed' "
              "AND action!='replace_instance' AND opened_at>=?", (instance_id, since))
    return r[0]["n"] > 0


def recovery_stats():
    rows = _rows("SELECT status, mttr_seconds, recovery_seconds, detection_seconds FROM incidents "
                 "WHERE action NOT IN ('alert_only')")
    done = [r for r in rows if r["status"] in ("resolved", "failed")]
    ok = [r for r in done if r["status"] == "resolved" and r["mttr_seconds"] is not None]
    avg = lambda k: round(sum(r[k] for r in ok if r[k] is not None) / max(len(ok), 1), 1) if ok else None
    return {"incidents_with_action": len(rows), "completed": len(done), "successful": len(ok),
            "success_rate_pct": round(100 * len(ok) / len(done), 1) if done else None,
            "avg_mttr_seconds": avg("mttr_seconds"), "avg_recovery_seconds": avg("recovery_seconds"),
            "avg_detection_seconds": avg("detection_seconds")}
