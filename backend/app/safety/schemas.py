
from enum import Enum
from pydantic import BaseModel, Field


class RiskLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class SafetyResult(BaseModel):
    allowed: bool
    risk_level: RiskLevel
    reason: str
    violations: list[str] = Field(default_factory=list)
