# Cloud setup notes (Phase 2b - NOT part of the tested local demo)

1. AWS Billing -> create a **budget alarm** (e.g. $5) BEFORE launching anything.
2. Launch one `t2.micro`/`t3.micro` (free tier) Amazon Linux instance. Open ports 22 and 8000 only to YOUR IP.
3. On the instance: install Python, `git clone` the repo, `pip install psutil requests pydantic`,
   then run:  `python -m monitoring.collector --instance-id i-xxxx --source ec2 --backend http://<backend-ip>:8000 --latency-target <backend-ip>:8000`
4. Credentials: use `aws configure` locally. Never put keys in code or git.
5. To let the backend act on AWS: set `CLOUDHAWK_CLOUD_MODE=aws`, keep `CLOUDHAWK_AWS_DRY_RUN=1` first,
   and set CLOUDHAWK_ASG_NAME / CLOUDHAWK_TARGET_GROUP_ARN / CLOUDHAWK_RESTART_CMD (see backend/healing.py).
