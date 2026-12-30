import json
from typing import Any

from app.core.interfaces import EvaluationResult
from app.safety.config import safety_config
from app.safety.safety_pipeline import safety_pipeline
from app.safety.structured_output import validate_structured_output
from app.schemas.task import Task


class SentinelOutputEvaluator:
    """Validate structured agent output before publication."""

    def evaluate(
        self,
        task: Task,
        output: dict[str, Any],
    ) -> EvaluationResult:
        if not isinstance(task, Task):
            return EvaluationResult(
                passed=False,
                reasons=["invalid_task"],
            )

        if not isinstance(output, dict):
            return EvaluationResult(
                passed=False,
                reasons=["invalid_output_type"],
            )

        if not output:
            return EvaluationResult(
                passed=False,
                reasons=["empty_output"],
            )

        # Provisional result contract. Confirm with P1 and P5.
        answer = output.get("answer")

        if not isinstance(answer, str) or not answer.strip():
            return EvaluationResult(
                passed=False,
                reasons=["missing_or_invalid_answer"],
            )

        try:
            serialized_output = json.dumps(
                output,
                ensure_ascii=False,
                allow_nan=False,
            )
        except (TypeError, ValueError, RecursionError):
            return EvaluationResult(
                passed=False,
                reasons=["invalid_output_structure"],
            )

        if len(serialized_output) > safety_config.max_output_length:
            return EvaluationResult(
                passed=False,
                reasons=["output_too_long"],
            )

        answer_result = safety_pipeline.check_output(answer)

        if not answer_result.allowed:
            return EvaluationResult(
                passed=False,
                reasons=answer_result.violations,
            )

        output_result = safety_pipeline.check_output(serialized_output)

        if not output_result.allowed:
            return EvaluationResult(
                passed=False,
                reasons=output_result.violations,
            )

        return validate_structured_output(output)
