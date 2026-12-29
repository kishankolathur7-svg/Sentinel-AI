
import math

from dataclasses import dataclass
from enum import Enum

from .metrics import (
    EvaluationMetrics,
    calculate_metrics,
    tokenize,
)

from ..safety.output_validator import (
    validate_output,
)

from ..safety.schemas import SafetyResult


class EvaluationMode(str, Enum):

    EXACT_MATCH = "exact_match"
    TOKEN_F1 = "token_f1"


@dataclass(frozen=True)
class EvaluationConfig:

    mode: EvaluationMode = EvaluationMode.TOKEN_F1

    min_f1_score: float = 0.80

    def __post_init__(self):

        if not isinstance(
            self.mode,
            EvaluationMode,
        ):
            raise ValueError(
                "Invalid evaluation mode"
            )

        if (
            isinstance(self.min_f1_score, bool)
            or not isinstance(
                self.min_f1_score,
                (int, float),
            )
        ):
            raise ValueError(
                "min_f1_score must be a number"
            )

        if not math.isfinite(self.min_f1_score):
            raise ValueError(
                "min_f1_score must be finite"
            )

        if not 0 < self.min_f1_score <= 1:
            raise ValueError(
                "min_f1_score must be greater "
                "than 0 and at most 1"
            )


@dataclass(frozen=True)
class EvaluationResult:

    passed: bool
    metrics: EvaluationMetrics | None
    safety_result: SafetyResult
    mode: EvaluationMode
    reason: str


class ResponseEvaluator:

    def __init__(
        self,
        config: EvaluationConfig | None = None,
    ):

        self.config = (
            config
            if config is not None
            else EvaluationConfig()
        )

    def evaluate(
        self,
        expected: str,
        actual: object,
    ) -> EvaluationResult:

        if not isinstance(expected, str):

            raise TypeError(
                "Expected answer must be a string"
            )

        if not tokenize(expected):

            raise ValueError(
                "Expected answer must contain "
                "at least one token"
            )

        safety_result = validate_output(actual)

        if not safety_result.allowed:

            return EvaluationResult(
                passed=False,
                metrics=None,
                safety_result=safety_result,
                mode=self.config.mode,
                reason="Output safety validation failed",
            )

        metrics = calculate_metrics(
            expected,
            actual,
        )

        if self.config.mode == EvaluationMode.EXACT_MATCH:

            passed = metrics.exact_match == 1.0

        else:

            passed = (
                metrics.f1_score
                >= self.config.min_f1_score
            )

        reason = (
            "Evaluation criteria satisfied"
            if passed
            else "Evaluation criteria not satisfied"
        )

        return EvaluationResult(
            passed=passed,
            metrics=metrics,
            safety_result=safety_result,
            mode=self.config.mode,
            reason=reason,
        )


response_evaluator = ResponseEvaluator()
