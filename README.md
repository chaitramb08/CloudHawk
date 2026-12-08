# CloudHawk
AI-powered cloud monitoring, anomaly detection (Isolation Forest) and self-healing with a Streamlit dashboard.

## Run it (Windows PowerShell, from this folder)
    .\setup.ps1              # one time: venv + dependencies + self-check
    .\start_cloudhawk.ps1    # opens 4 windows; dashboard at http://localhost:8501

If scripts are blocked: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`
Manual way (4 terminals, venv activated): see "Manual commands" below.

## Demo (your main presentation flow)
1. Dashboard -> **Overview**: `local_server` (real metrics from your PC) + `server_02/03` (SAMPLE data).
2. **Failure Simulation** -> pick instance in the sidebar -> click e.g. *CPU overload*.
3. **AI Prediction**: anomaly score jumps, risk turns Critical, cause is shown.
4. **Self-Healing**: incident appears -> action executes -> status goes `verifying` -> `resolved`; MTTR shown.
5. Try *Stubborn crash*: restart fails verification, CloudHawk escalates to replace_instance.
6. *Disk full* is alert-only on purpose (no safe automatic fix).

## What is real and what is not
| Part | Status |
|---|---|
| psutil metrics from your PC, SQLite storage, FastAPI, Streamlit | Real, tested |
| Isolation Forest + risk + cause | Real ML, but **trained on synthetic sample data** until you run `python -m ml_engine.retrain_from_db` on real collected metrics |
| Failure simulation | Overlay on incoming metrics, labelled `simulated`. Nothing is truly broken |
| Healing actions | **MockCloud**: simulated fleet, no AWS touched. Safe default |
| AWS EC2 / boto3 actions | Code written in `backend/healing.py`, **dry-run by default, NOT tested on real AWS** |
| CloudWatch, load balancer, Docker, report, slides | Not done |

## Honest limitations (put these in your report)
- `anomaly_score` is a percentile rank vs. normal training data. It is NOT a failure probability, which stays unavailable without labelled real failures.
- Evaluation numbers (`python -m ml_engine.model_testing`) use synthetic labelled data we defined, so they show the pipeline works, not real-world accuracy. Single-metric faults such as disk-full are detected less reliably (~55% of readings) than multi-metric faults.
- "Probable cause" is a documented heuristic on top of the ML flag, not a learned classifier.
- Availability on the dashboard = share of recent readings that were not Critical (an estimate).
- Sample-trained model may show occasional Warnings on unusual machines (e.g. RAM very low). Warnings never trigger actions. Retrain on real data to fix.

## Safeguards built in
Debounce (2 consecutive Critical readings), per-instance cooldown, max actions/hour, allowed-actions list,
approval required for replace_instance when not in mock mode, every action logged, recovery verified after each action,
escalation if a fix fails, alert-only when no safe fix exists.

## Manual commands
    python -m uvicorn backend.main:app --port 8000
    python -m monitoring.collector --instance-id local_server
    python -m simulation.sample_fleet --count 2
    python -m streamlit run dashboard/app.py
    python -m simulation.failure_simulator --scenario cpu_overload --instance local_server
    python -m simulation.run_scenarios         # Phase 7 table -> data/scenario_results.csv
    python -m ml_engine.model_testing          # model metrics + graph in docs/
    python -m pytest -q tests                  # 12 end-to-end tests

## Going to AWS later (read monitoring/cloud_setup.md first)
Set a billing alarm, use a t2/t3.micro, keep `CLOUDHAWK_AWS_DRY_RUN=1` until you've watched the dry-run log.
Never commit keys or .pem files.

## Layout
monitoring/ (Member 1) · ml_engine/ (Member 2) · backend/, dashboard/, simulation/ (Member 3) · common/ shared schema

## Docker (optional - needs Docker Desktop)
    docker compose up --build        # backend :8000, dashboard :8501, sample fleet
    python -m monitoring.collector   # run on your PC (NOT in Docker) to feed real metrics
    docker compose logs -f backend
    docker compose down              # add -v to also delete the stored database
    docker compose run --rm backend python -m pytest -q tests
Settings go in a `.env` file (copy `.env.example`). It is git-ignored. Never put AWS keys in git or in the image.
The collector is deliberately outside Docker: inside a container psutil would measure the container, not your PC.
**Status:** the compose/Dockerfile were validated (YAML parses, same commands and env tested outside Docker) but the
image itself has not been built by the authors yet. Tell us if `docker compose up --build` fails.

## GitHub workflow
See docs/github_workflow.md. CI (`.github/workflows/ci.yml`) runs the 12 tests and a Docker build on every push / pull request.
