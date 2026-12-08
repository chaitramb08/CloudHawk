"""Fetch real EC2 metrics from AWS CloudWatch using Boto3."""

import json
import os
from datetime import datetime, timedelta, timezone

import boto3

REGION = os.getenv("AWS_REGION", "us-east-1")
INSTANCE_ID = os.getenv(
    "CLOUDHAWK_EC2_INSTANCE_ID",
    "i-02e44a40fafea77ed"
)

PERIOD = 300


def latest_metric(client, metric_name, statistic):
    end = datetime.now(timezone.utc)
    start = end - timedelta(hours=1)

    response = client.get_metric_statistics(
        Namespace="AWS/EC2",
        MetricName=metric_name,
        Dimensions=[{"Name": "InstanceId", "Value": INSTANCE_ID}],
        StartTime=start,
        EndTime=end,
        Period=PERIOD,
        Statistics=[statistic]
    )

    points = response.get("Datapoints", [])

    if not points:
        return None

    latest = max(points, key=lambda p: p["Timestamp"])

    return {
        "value": latest[statistic],
        "timestamp": latest["Timestamp"].isoformat(),
        "unit": latest.get("Unit")
    }


def collect_aws_metrics():
    client = boto3.client("cloudwatch", region_name=REGION)

    metrics = {
        "instance_id": INSTANCE_ID,
        "region": REGION,
        "source": "AWS CloudWatch",
        "cpu": latest_metric(client, "CPUUtilization", "Average"),
        "network_in": latest_metric(client, "NetworkIn", "Sum"),
        "network_out": latest_metric(client, "NetworkOut", "Sum"),
        "status_check_failed": latest_metric(
            client, "StatusCheckFailed", "Maximum"
        )
    }

    if metrics["cpu"] is None:
        raise RuntimeError("No CPU datapoints found for this EC2 instance.")

    return metrics


if __name__ == "__main__":
    print(json.dumps(collect_aws_metrics(), indent=4, default=str))
