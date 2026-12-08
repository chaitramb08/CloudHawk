"""
Self-healing actions: restart_service, scale_out, reroute_traffic, replace_instance.

MockCloud (default)  - in-memory fake fleet. Safe. Used for the demo and all tests.
AwsCloud             - real boto3 calls, DRY-RUN by default. WRITTEN BUT NOT TESTED against real AWS.
                       Env vars needed: CLOUDHAWK_ASG_NAME, CLOUDHAWK_TARGET_GROUP_ARN, CLOUDHAWK_RESTART_CMD
                       The instance_id sent by the collector must be the real EC2 id (i-0abc...).
"""
import os
import time
from typing import Tuple

from common import config


class MockCloud:
    def __init__(self):
        self.fleet = {}

    def _inst(self, iid):
        return self.fleet.setdefault(iid, {"cloud_id": f"i-mock-{len(self.fleet)+1:04d}", "capacity": 1,
                                           "traffic_weight": 100, "restarts": 0, "replacements": 0})

    def execute(self, action: str, iid: str) -> Tuple[bool, str]:
        time.sleep(config.MOCK_ACTION_DELAY)      # pretend the cloud API takes a moment
        i = self._inst(iid)
        if action == "restart_service":
            i["restarts"] += 1
            return True, f"[mock] restarted application service on {i['cloud_id']}"
        if action == "scale_out":
            i["capacity"] += 1
            return True, f"[mock] scaled out: capacity now {i['capacity']} instance(s) behind {iid}"
        if action == "reroute_traffic":
            i["traffic_weight"] = 0
            return True, f"[mock] traffic weight for {i['cloud_id']} set to 0 (rerouted to healthy peers)"
        if action == "replace_instance":
            old = i["cloud_id"]
            i["replacements"] += 1
            i["cloud_id"] = f"i-mock-{int(time.time()) % 100000:05d}"
            i["traffic_weight"] = 100
            return True, f"[mock] replaced {old} with new instance {i['cloud_id']}"
        return False, f"unknown action {action}"


class AwsCloud:
    def __init__(self, dry_run: bool):
        self.dry = dry_run

    def execute(self, action: str, iid: str) -> Tuple[bool, str]:
        import boto3
        try:
            if action == "scale_out":
                asg = os.environ["CLOUDHAWK_ASG_NAME"]
                client = boto3.client("autoscaling")
                g = client.describe_auto_scaling_groups(AutoScalingGroupNames=[asg])["AutoScalingGroups"][0]
                new = min(g["DesiredCapacity"] + 1, g["MaxSize"])
                desc = f"set ASG {asg} desired capacity {g['DesiredCapacity']} -> {new}"
                if self.dry:
                    return True, "DRY-RUN: would " + desc
                client.set_desired_capacity(AutoScalingGroupName=asg, DesiredCapacity=new)
                return True, desc
            if action == "replace_instance":
                desc = f"terminate {iid} inside its Auto Scaling group (ASG launches a replacement)"
                if self.dry:
                    return True, "DRY-RUN: would " + desc
                boto3.client("autoscaling").terminate_instance_in_auto_scaling_group(
                    InstanceId=iid, ShouldDecrementDesiredCapacity=False)
                return True, desc
            if action == "reroute_traffic":
                tg = os.environ["CLOUDHAWK_TARGET_GROUP_ARN"]
                desc = f"deregister {iid} from target group"
                if self.dry:
                    return True, "DRY-RUN: would " + desc
                boto3.client("elbv2").deregister_targets(TargetGroupArn=tg, Targets=[{"Id": iid}])
                return True, desc
            if action == "restart_service":
                cmd = os.environ["CLOUDHAWK_RESTART_CMD"]      # e.g. "sudo systemctl restart myapp"
                desc = f"run '{cmd}' on {iid} via SSM"
                if self.dry:
                    return True, "DRY-RUN: would " + desc
                boto3.client("ssm").send_command(InstanceIds=[iid], DocumentName="AWS-RunShellScript",
                                                 Parameters={"commands": [cmd]})
                return True, desc
            return False, f"unknown action {action}"
        except KeyError as e:
            return False, f"missing environment variable {e}"
        except Exception as e:                                  # AWS errors must never crash the backend
            return False, f"AWS error: {e}"


_provider = None


def provider():
    global _provider
    if _provider is None:
        _provider = AwsCloud(config.AWS_DRY_RUN) if config.CLOUD_MODE == "aws" else MockCloud()
    return _provider


def execute(action: str, instance_id: str) -> Tuple[bool, str]:
    return provider().execute(action, instance_id)


def fleet_state():
    p = provider()
    return p.fleet if isinstance(p, MockCloud) else {}
