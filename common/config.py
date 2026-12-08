"""Central settings. Override any of them with environment variables."""
import os


def _env(name, default):
    """Environment variable, but an empty value counts as unset (Docker Compose can pass empty strings)."""
    v = os.getenv(name)
    return default if v is None or v == "" else v


BACKEND_URL = _env("CLOUDHAWK_BACKEND", "http://127.0.0.1:8000")
DB_PATH = _env("CLOUDHAWK_DB", "data/cloudhawk.db")
MODEL_PATH = _env("CLOUDHAWK_MODEL", "data/model.joblib")

# "mock" = simulated cloud (safe, default).  "aws" = real boto3 calls.
CLOUD_MODE = _env("CLOUDHAWK_CLOUD_MODE", "mock")
# Even in aws mode nothing real happens unless you set this to 0.
AWS_DRY_RUN = _env("CLOUDHAWK_AWS_DRY_RUN", "1") == "1"
# Replacing an instance is destructive: needs a human click unless this is on.
# Default: automatic only in mock mode.
AUTO_APPROVE_REPLACE = _env("CLOUDHAWK_AUTO_APPROVE_REPLACE", "1" if CLOUD_MODE == "mock" else "0") == "1"

ALLOWED_ACTIONS = set(_env("CLOUDHAWK_ALLOWED_ACTIONS", "restart_service,scale_out,reroute_traffic,replace_instance").split(","))

COOLDOWN_SECONDS = int(_env("CLOUDHAWK_COOLDOWN", "30"))     # min gap between actions per instance
MAX_ACTIONS_PER_HOUR = int(_env("CLOUDHAWK_MAX_ACTIONS_HOUR", "8"))
CONSECUTIVE_CRITICAL = int(_env("CLOUDHAWK_CONSEC_CRITICAL", "2"))  # debounce before acting
VERIFY_OK_NEEDED = 2        # consecutive non-critical readings that prove recovery
VERIFY_MAX_READINGS = 6     # give up verification after this many readings
STALE_SECONDS = int(_env("CLOUDHAWK_STALE_SECONDS", "20"))  # no data => Unreachable
MOCK_ACTION_DELAY = float(_env("CLOUDHAWK_MOCK_DELAY", "1.0"))
