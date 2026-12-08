
"""
CloudHawk EC2 collector using AWS Systems Manager.

Runs on the laptop. Collects real metrics from EC2 through SSM
and forwards them to the existing CloudHawk backend.
"""

import argparse
import base64
import json
import time
from datetime import datetime, timezone

import boto3
import requests

from common import config
from common.schemas import DataSource, Metric


REMOTE_SCRIPT = r'''
import json
import time
import socket
import shutil

def cpu_snapshot():
    with open("/proc/stat") as f:
        values = list(map(int, f.readline().split()[1:]))
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    return sum(values), idle

def network_snapshot():
    rx = tx = 0
    with open("/proc/net/dev") as f:
        for line in f.readlines()[2:]:
            if ":" not in line:
                continue
            interface, data = line.split(":", 1)
            if interface.strip() == "lo":
                continue
            values = list(map(int, data.split()))
            rx += values[0]
            tx += values[8]
    return rx, tx

def latency():
    start = time.perf_counter()
    try:
        with socket.create_connection(
            ("169.254.169.253", 53), timeout=2
        ):
            return max(1.0, (time.perf_counter() - start) * 1000)
    except OSError:
        return 2000.0

cpu1 = cpu_snapshot()
net1 = network_snapshot()
time.sleep(1)
cpu2 = cpu_snapshot()
net2 = network_snapshot()

total_delta = cpu2[0] - cpu1[0]
idle_delta = cpu2[1] - cpu1[1]

cpu = (
    100 * (1 - idle_delta / total_delta)
    if total_delta > 0 else 0
)

mem = {}
with open("/proc/meminfo") as f:
    for line in f:
        key, value = line.split(":", 1)
        mem[key] = int(value.strip().split()[0])

memory = (
    100 * (mem["MemTotal"] - mem["MemAvailable"])
    / mem["MemTotal"]
)

disk = shutil.disk_usage("/")
disk_percent = 100 * disk.used / disk.total

rx_rate = max(0, (net2[0] - net1[0]) * 8 / 1000)
tx_rate = max(0, (net2[1] - net1[1]) * 8 / 1000)

print(json.dumps({
    "cpu_usage": round(cpu, 2),
    "memory_usage": round(memory, 2),
    "disk_usage": round(disk_percent, 2),
    "network_latency": round(latency(), 2),
    "network_sent_kbps": round(tx_rate, 2),
    "network_recv_kbps": round(rx_rate, 2)
}))
'''


def collect_remote(ssm, instance_id):
    encoded = base64.b64encode(
        REMOTE_SCRIPT.encode("utf-8")
    ).decode("ascii")

    command = (
        f"python3 -c \"import base64; "
        f"exec(base64.b64decode('{encoded}'))\""
    )

    response = ssm.send_command(
        InstanceIds=[instance_id],
        DocumentName="AWS-RunShellScript",
        Parameters={"commands": [command]},
        TimeoutSeconds=30
    )

    command_id = response["Command"]["CommandId"]

    terminal = {"Success", "Failed", "TimedOut", "Cancelled"}

    for _ in range(30):
        try:
            result = ssm.get_command_invocation(
                CommandId=command_id,
                InstanceId=instance_id
            )

            if result["Status"] in terminal:
                if result["Status"] != "Success":
                    raise RuntimeError(
                        result.get("StandardErrorContent")
                        or result["StatusDetails"]
                    )

                output = result["StandardOutputContent"].strip()
                return json.loads(output)

        except ssm.exceptions.InvocationDoesNotExist:
            pass

        time.sleep(1)

    raise TimeoutError("EC2 metric collection timed out.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--instance-id",
        default="i-02e44a40fafea77ed"
    )
    parser.add_argument("--region", default="us-east-1")
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--backend", default=config.BACKEND_URL)
    args = parser.parse_args()

    ssm = boto3.client("ssm", region_name=args.region)

    print("CloudHawk AWS SSM Collector")
    print("EC2:", args.instance_id)
    print("Backend:", args.backend)
    print("Interval:", args.interval, "seconds")
    print("-" * 50)

    while True:
        try:
            values = collect_remote(ssm, args.instance_id)

            metric = Metric(
                instance_id=args.instance_id,
                timestamp=datetime.now(timezone.utc),
                source=DataSource.EC2,
                **values
            )

            response = requests.post(
                f"{args.backend}/metrics",
                data=metric.model_dump_json(),
                headers={"Content-Type": "application/json"},
                timeout=10
            )
            response.raise_for_status()

            prediction = response.json()["prediction"]

            print(
                f"EC2 | CPU {metric.cpu_usage:.1f}% | "
                f"RAM {metric.memory_usage:.1f}% | "
                f"Disk {metric.disk_usage:.1f}% | "
                f"Risk: {prediction['risk_level']}"
            )

        except Exception as error:
            print(
                "[COLLECTION ERROR]",
                type(error).__name__,
                str(error)
            )

        time.sleep(args.interval)


if __name__ == "__main__":
    main()
