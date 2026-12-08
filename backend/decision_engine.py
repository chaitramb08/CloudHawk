"""Decides WHICH recovery action fits a diagnosed cause, and whether policy ALLOWS it."""
from common import config
from ml_engine.anomaly_model import (CAUSE_CPU, CAUSE_CRASH, CAUSE_DOWN, CAUSE_MEM, CAUSE_NET)
from backend import incident_logs

ACTION_FOR_CAUSE = {
    CAUSE_CPU: "scale_out",
    CAUSE_MEM: "restart_service",
    CAUSE_CRASH: "restart_service",
    CAUSE_NET: "reroute_traffic",
    CAUSE_DOWN: "replace_instance",
}


def choose_action(cause: str, instance_id: str) -> str:
    action = ACTION_FOR_CAUSE.get(cause, "alert_only")   # unknown/disk => humans decide
    # Escalate: a recent non-replace fix already failed on this instance
    if action not in ("alert_only", "replace_instance") and incident_logs.recent_failed_non_replace(instance_id):
        return "replace_instance"
    return action


def check_policy(instance_id: str, action: str, approved: bool):
    """Returns (verdict, reason). verdict: allow | needs_approval | blocked."""
    if action not in config.ALLOWED_ACTIONS:
        return "blocked", f"Action '{action}' is not in the allowed-actions list (permission check)."
    since = incident_logs.seconds_since_last_action(instance_id)
    if since is not None and since < config.COOLDOWN_SECONDS:
        return "blocked", f"Cooldown: last action on this instance was {since:.0f}s ago (min {config.COOLDOWN_SECONDS}s)."
    if incident_logs.actions_last_hour(instance_id) >= config.MAX_ACTIONS_PER_HOUR:
        return "blocked", f"Rate limit: {config.MAX_ACTIONS_PER_HOUR} actions/hour reached for this instance."
    if action == "replace_instance" and not (approved or config.AUTO_APPROVE_REPLACE):
        return "needs_approval", "Replacing an instance is destructive - waiting for human approval."
    return "allow", "ok"
