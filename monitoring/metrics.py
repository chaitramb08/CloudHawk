"""Collect one real metric snapshot from THIS machine using psutil."""
import os
import socket
import time
from datetime import datetime
from typing import Tuple

import psutil

from common.schemas import DataSource, Metric

_prev = {"t": None, "sent": 0, "recv": 0}


def measure_latency_ms(host: str, port: int, timeout: float = 2.0) -> float:
    """TCP connect time to host:port in ms (timeout value if unreachable). Floored at 1 ms."""
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            pass
        return max(1.0, (time.perf_counter() - start) * 1000)
    except OSError:
        return timeout * 1000


def _net_rates() -> Tuple[float, float]:
    c = psutil.net_io_counters()
    now = time.time()
    if _prev["t"] is None:
        sent = recv = 0.0
    else:
        dt = max(now - _prev["t"], 1e-6)
        sent = (c.bytes_sent - _prev["sent"]) * 8 / 1000 / dt
        recv = (c.bytes_recv - _prev["recv"]) * 8 / 1000 / dt
    _prev.update(t=now, sent=c.bytes_sent, recv=c.bytes_recv)
    return max(sent, 0.0), max(recv, 0.0)


def collect_metrics(instance_id: str, latency_target=("127.0.0.1", 8000),
                    source: DataSource = DataSource.LOCAL) -> Metric:
    cpu = psutil.cpu_percent(interval=0.5)
    mem = psutil.virtual_memory().percent
    disk = psutil.disk_usage(os.path.abspath(os.sep)).percent
    sent, recv = _net_rates()
    return Metric(
        instance_id=instance_id,
        cpu_usage=cpu, memory_usage=mem, disk_usage=disk,
        network_latency=measure_latency_ms(*latency_target),
        timestamp=datetime.now().replace(microsecond=0),
        network_sent_kbps=round(sent, 2), network_recv_kbps=round(recv, 2),
        source=source,
    )


if __name__ == "__main__":
    print(collect_metrics("local_server").model_dump_json(indent=2))
