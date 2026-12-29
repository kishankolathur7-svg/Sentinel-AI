
import math

from dataclasses import dataclass
from enum import Enum
from time import perf_counter
from typing import Awaitable, Callable

from .dataset import EvaluationCase

from .evaluator import (
    EvaluationResult,
    ResponseEvaluator,
)

from ..reliability.exceptions import (
    SentinelError,
)

from ..safety.safety_pipeline import (
    safety_pipeline,
)


ResponseProvider = Callable[
    [str],
    Awaitable[object],
]


class EvaluationStatus(str, Enum):

    PASSED = "passed"
    FAILED = "failed"
    ERROR = "error"


@dataclass(frozen=True)
class CaseRunResult:

    case_id: str
    category: str
    status: EvaluationStatus
    evaluation: EvaluationResult | None
    duration_ms: float
    error_code: str | None = None


@dataclass(frozen=True)
class CategorySummary:

    category: str
    total_cases: int
    passed_cases: int
    failed_cases: int
    error_cases: int
    pass_rate: float


@dataclass(frozen=True)
class EvaluationReport:

    total_cases: int
    passed_cases: int
    failed_cases: int
    error_cases: int

    pass_rate: float

    scored_cases: int
    safety_rejected_cases: int

    average_exact_match: float | None
    average_precision: float | None
    average_recall: float | None
    average_f1_score: float | None

    average_duration_ms: float
    total_duration_ms: float

    category_summaries: tuple[
        CategorySummary, ...
    ]

    results: tuple[CaseRunResult, ...]


class EvaluationRunner:

    def __init__(
        self,
        provider: ResponseProvider,
        timeout_seconds: float = 30.0,
    ):

        if not callable(provider):

            raise TypeError(
                "Response provider must be callable"
            )

        if (
            isinstance(timeout_seconds, bool)
            or not isinstance(
                timeout_seconds,
                (int, float),
            )
            or not math.isfinite(timeout_seconds)
            or timeout_seconds <= 0
        ):

            raise ValueError(
                "Timeout must be a positive finite number"
            )

        self.provider = provider

        self.timeout_seconds = timeout_seconds

    async def run_case(
        self,
        case: EvaluationCase,
    ) -> CaseRunResult:

        import asyncio

        start_time = perf_counter()

        input_result = safety_pipeline.check_input(
            case.prompt
        )

        if not input_result.allowed:

            return CaseRunResult(
                case_id=case.case_id,
                category=case.category,
                status=EvaluationStatus.ERROR,
                evaluation=None,
                duration_ms=(
                    perf_counter() - start_time
                ) * 1000,
                error_code="INPUT_SAFETY_REJECTED",
            )

        evaluator = ResponseEvaluator(
            case.get_config()
        )

        deadline = asyncio.timeout(
            self.timeout_seconds
        )

        try:

            async with deadline:

                actual = await self.provider(
                    case.prompt
                )

        except TimeoutError:

            error_code = (
                "OPERATION_TIMEOUT"
                if deadline.expired()
                else "PROVIDER_ERROR"
            )

        except SentinelError as error:

            error_code = error.error_code

        except Exception:

            error_code = "PROVIDER_ERROR"

        else:

            if deadline.expired():

                error_code = "OPERATION_TIMEOUT"

            else:

                evaluation = evaluator.evaluate(
                    expected=case.expected_answer,
                    actual=actual,
                )

                status = (
                    EvaluationStatus.PASSED
                    if evaluation.passed
                    else EvaluationStatus.FAILED
                )

                return CaseRunResult(
                    case_id=case.case_id,
                    category=case.category,
                    status=status,
                    evaluation=evaluation,
                    duration_ms=(
                        perf_counter() - start_time
                    ) * 1000,
                )

        return CaseRunResult(
            case_id=case.case_id,
            category=case.category,
            status=EvaluationStatus.ERROR,
            evaluation=None,
            duration_ms=(
                perf_counter() - start_time
            ) * 1000,
            error_code=error_code,
        )

    async def run(
        self,
        cases: list[EvaluationCase],
    ) -> EvaluationReport:

        cases = tuple(cases)

        if not cases:

            raise ValueError(
                "Evaluation cases cannot be empty"
            )

        seen_ids = set()

        for case in cases:

            if not isinstance(
                case,
                EvaluationCase,
            ):

                raise TypeError(
                    "Invalid evaluation case"
                )

            normalized_id = (
                case.case_id.strip().casefold()
            )

            if normalized_id in seen_ids:

                raise ValueError(
                    "Duplicate evaluation case ID"
                )

            seen_ids.add(normalized_id)

        start_time = perf_counter()

        results = []

        for case in cases:

            result = await self.run_case(case)

            results.append(result)

        total_duration_ms = (
            perf_counter() - start_time
        ) * 1000

        return self._build_report(
            results,
            total_duration_ms,
        )

    @staticmethod
    def _build_report(
        results: list[CaseRunResult],
        total_duration_ms: float,
    ) -> EvaluationReport:

        total = len(results)

        passed = sum(
            result.status == EvaluationStatus.PASSED
            for result in results
        )

        failed = sum(
            result.status == EvaluationStatus.FAILED
            for result in results
        )

        errors = sum(
            result.status == EvaluationStatus.ERROR
            for result in results
        )

        scored_metrics = [
            result.evaluation.metrics
            for result in results
            if result.evaluation is not None
            and result.evaluation.metrics is not None
        ]

        safety_rejected = sum(
            result.error_code == "INPUT_SAFETY_REJECTED"
            or (
                result.evaluation is not None
                and not result.evaluation.safety_result.allowed
            )
            for result in results
        )

        def average_metric(
            name: str,
        ) -> float | None:

            if not scored_metrics:

                return None

            return sum(
                getattr(metric, name)
                for metric in scored_metrics
            ) / len(scored_metrics)

        grouped = {}

        for result in results:

            category = (
                result.category.strip().casefold()
            )

            grouped.setdefault(
                category,
                [],
            ).append(result)

        summaries = []

        for category, items in sorted(
            grouped.items()
        ):

            category_passed = sum(
                item.status == EvaluationStatus.PASSED
                for item in items
            )

            category_failed = sum(
                item.status == EvaluationStatus.FAILED
                for item in items
            )

            category_errors = sum(
                item.status == EvaluationStatus.ERROR
                for item in items
            )

            summaries.append(
                CategorySummary(
                    category=category,
                    total_cases=len(items),
                    passed_cases=category_passed,
                    failed_cases=category_failed,
                    error_cases=category_errors,
                    pass_rate=(
                        category_passed / len(items)
                    ),
                )
            )

        return EvaluationReport(
            total_cases=total,
            passed_cases=passed,
            failed_cases=failed,
            error_cases=errors,

            pass_rate=passed / total,

            scored_cases=len(scored_metrics),

            safety_rejected_cases=safety_rejected,

            average_exact_match=average_metric(
                "exact_match"
            ),

            average_precision=average_metric(
                "precision"
            ),

            average_recall=average_metric(
                "recall"
            ),

            average_f1_score=average_metric(
                "f1_score"
            ),

            average_duration_ms=sum(
                result.duration_ms
                for result in results
            ) / total,

            total_duration_ms=total_duration_ms,

            category_summaries=tuple(summaries),

            results=tuple(results),
        )
