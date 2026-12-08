"""
CloudHawk shared data contract.
Every module (monitoring, ML, backend, dashboard) imports these models.
"""
from datetime import datetime
from enum import Enum
from typing import List, Optional

from pydantic import BaseModel, Field


class DataSource(str, Enum):
    """Where a metric came from, so sample data is never confused with real data."""
    SAMPLE = "sample"        # generated for development only
    LOCAL = "local"          # real metrics from this PC (psutil)
    EC2 = "ec2"              # real metrics from an AWS EC2 instance
    SIMULATED = "simulated"  # real/sample baseline with an injected failure


class RiskLevel(str, Enum):
    HEALTHY = "Healthy"
    WARNING = "Warning"
    CRITICAL = "Critical"


class Metric(BaseModel):
    instance_id: str
    cpu_usage: float = Field(ge=0, le=100, description="Percent")
    memory_usage: float = Field(ge=0, le=100, description="Percent")
    disk_usage: float = Field(ge=0, le=100, description="Percent")
    network_latency: float = Field(ge=0, description="Milliseconds")
    timestamp: datetime
    packet_loss: Optional[float] = Field(default=None, ge=0, le=100)
    network_sent_kbps: Optional[float] = Field(default=None, ge=0)
    network_recv_kbps: Optional[float] = Field(default=None, ge=0)
    source: DataSource = DataSource.LOCAL


class Prediction(BaseModel):
    instance_id: str
    timestamp: datetime
    is_anomaly: bool
    # 0.0 = typical, 1.0 = more unusual than everything seen in training.
    # This is a PERCENTILE RANK of the Isolation Forest score, NOT a probability.
    anomaly_score: float = Field(ge=0, le=1)
    risk_level: RiskLevel
    abnormal_metrics: List[str] = Field(default_factory=list)
    probable_cause: str = "none"
    # Stays None: we have no labelled real failure data to calibrate against.
    failure_probability: Optional[float] = Field(default=None, ge=0, le=1)
