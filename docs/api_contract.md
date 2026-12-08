# CloudHawk API contract (v1.0 - implemented and tested)

Metric (collector -> backend): see common/schemas.py `Metric`.
Prediction (ML -> backend/dashboard): see `Prediction`. `anomaly_score` is a percentile rank, not a probability.
`failure_probability` is always null (no calibration data).

| Method | Path | Purpose |
|---|---|---|
| POST | /metrics | Receive Metric -> ML -> decision -> healing; returns prediction + incident_id |
| GET | /instances | Latest status per instance |
| GET | /instances/{id}/metrics?limit= | Metric history |
| GET | /instances/{id}/predictions?limit= | Prediction history |
| GET | /incidents, /actions | Incident log, recovery-action log |
| POST | /incidents/{id}/approve | Human approval for destructive action |
| POST | /simulate/{scenario}?instance_id= | Inject failure; /simulate/clear removes it |
| GET | /summary, /settings, /faults, /health | Dashboard KPIs, safeguards, active faults |

Interactive docs while running: http://localhost:8000/docs
