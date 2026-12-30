"""Configuration for the Sentinel-AI background worker process."""

import math
import os
from dataclasses import dataclass


@dataclass(frozen=True)
class WorkerConfig:
    """Validated runtime settings for ``AgentWorker``."""

    database_url: str | None = None
    artifact_root: str = "./uploads"
    poll_interval_seconds: float = 1.0
    lease_seconds: float = 60.0
    heartbeat_interval_seconds: float | None = None
    concurrency: int = 1
    max_attempts: int = 3
    retry_backoff_seconds: float = 5.0
    execution_deadline_seconds: float = 60.0
    shutdown_timeout_seconds: float = 30.0
    max_steps: int = 20

    def __post_init__(self) -> None:
        numeric_checks = (
            ("poll_interval_seconds", self.poll_interval_seconds),
            ("lease_seconds", self.lease_seconds),
            ("retry_backoff_seconds", self.retry_backoff_seconds),
            ("execution_deadline_seconds", self.execution_deadline_seconds),
            ("shutdown_timeout_seconds", self.shutdown_timeout_seconds),
        )
        for name, value in numeric_checks:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a number.")
            if not math.isfinite(value):
                raise ValueError(f"{name} must be finite.")
        if self.poll_interval_seconds <= 0:
            raise ValueError("poll_interval_seconds must be positive.")
        if self.lease_seconds <= 0:
            raise ValueError("lease_seconds must be positive.")
        if self.heartbeat_interval_seconds is not None:
            if isinstance(self.heartbeat_interval_seconds, bool) or not isinstance(
                self.heartbeat_interval_seconds, (int, float)
            ):
                raise ValueError("heartbeat_interval_seconds must be a number.")
            if not math.isfinite(self.heartbeat_interval_seconds):
                raise ValueError("heartbeat_interval_seconds must be finite.")
            if self.heartbeat_interval_seconds <= 0:
                raise ValueError("heartbeat_interval_seconds must be positive.")
        if self.retry_backoff_seconds < 0:
            raise ValueError("retry_backoff_seconds cannot be negative.")
        if self.execution_deadline_seconds <= 0:
            raise ValueError("execution_deadline_seconds must be positive.")
        if self.shutdown_timeout_seconds <= 0:
            raise ValueError("shutdown_timeout_seconds must be positive.")
        if type(self.concurrency) is not int or self.concurrency < 1:
            raise ValueError("concurrency must be a positive integer.")
        if type(self.max_attempts) is not int or self.max_attempts < 1:
            raise ValueError("max_attempts must be a positive integer.")
        if type(self.max_steps) is not int or self.max_steps < 1:
            raise ValueError("max_steps must be a positive integer.")

    @property
    def effective_heartbeat_interval_seconds(self) -> float:
        """Return the active lease renewal interval in seconds."""
        if self.heartbeat_interval_seconds is not None:
            return float(self.heartbeat_interval_seconds)
        return max(self.lease_seconds / 3.0, 0.05)

    @classmethod
    def from_env(cls) -> "WorkerConfig":
        """Load worker configuration from environment variables."""
        raw_heartbeat = os.environ.get("WORKER_HEARTBEAT_INTERVAL_SECONDS")
        return cls(
            database_url=os.environ.get("DATABASE_URL") or None,
            artifact_root=os.environ.get("ARTIFACT_ROOT", "./uploads"),
            poll_interval_seconds=float(os.environ.get("WORKER_POLL_INTERVAL_SECONDS", "1.0")),
            lease_seconds=float(os.environ.get("WORKER_LEASE_SECONDS", "60.0")),
            heartbeat_interval_seconds=float(raw_heartbeat) if raw_heartbeat else None,
            concurrency=int(os.environ.get("WORKER_CONCURRENCY", "1")),
            max_attempts=int(os.environ.get("WORKER_MAX_ATTEMPTS", "3")),
            retry_backoff_seconds=float(os.environ.get("WORKER_RETRY_BACKOFF_SECONDS", "5.0")),
            execution_deadline_seconds=float(
                os.environ.get("WORKER_EXECUTION_DEADLINE_SECONDS", "60.0")
            ),
            shutdown_timeout_seconds=float(
                os.environ.get("WORKER_SHUTDOWN_TIMEOUT_SECONDS", "30.0")
            ),
            max_steps=int(os.environ.get("WORKER_MAX_STEPS", "20")),
        )
