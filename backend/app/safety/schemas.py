from enum import StrEnum

from pydantic import BaseModel, Field


class RiskLevel(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SafetyResult(BaseModel):
    allowed: bool
    risk_level: RiskLevel
    reason: str
    violations: list[str] = Field(default_factory=list)
