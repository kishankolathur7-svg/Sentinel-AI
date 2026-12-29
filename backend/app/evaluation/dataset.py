
import json

from dataclasses import dataclass
from pathlib import Path

from .evaluator import (
    EvaluationConfig,
    EvaluationMode,
)

from .metrics import tokenize


class DatasetValidationError(ValueError):

    """Raised when an evaluation dataset is invalid."""


@dataclass(frozen=True)
class EvaluationCase:

    case_id: str
    prompt: str
    expected_answer: str
    category: str
    mode: EvaluationMode
    min_f1_score: float = 0.8

    def __post_init__(self):

        required_fields = (
            "case_id",
            "prompt",
            "expected_answer",
            "category",
        )

        for field_name in required_fields:

            value = getattr(self, field_name)

            if not isinstance(value, str):

                raise DatasetValidationError(
                    f"{field_name} must be a string"
                )

            if not value.strip():

                raise DatasetValidationError(
                    f"{field_name} cannot be empty"
                )

        if not tokenize(self.expected_answer):

            raise DatasetValidationError(
                "Expected answer must contain tokens"
            )

        try:

            self.get_config()

        except (ValueError, OverflowError) as error:

            raise DatasetValidationError(
                "Invalid evaluation configuration"
            ) from error

    def get_config(self) -> EvaluationConfig:

        return EvaluationConfig(
            mode=self.mode,
            min_f1_score=self.min_f1_score,
        )


def parse_case(data: object) -> EvaluationCase:

    if not isinstance(data, dict):

        raise DatasetValidationError(
            "Each evaluation case must be an object"
        )

    required_fields = {
        "case_id",
        "prompt",
        "expected_answer",
        "category",
        "mode",
    }

    allowed_fields = required_fields | {
        "min_f1_score"
    }

    missing_fields = (
        required_fields - data.keys()
    )

    if missing_fields:

        raise DatasetValidationError(
            "Missing required evaluation fields"
        )

    if data.keys() - allowed_fields:

        raise DatasetValidationError(
            "Unknown evaluation fields"
        )

    try:

        mode = EvaluationMode(data["mode"])

    except (ValueError, TypeError) as error:

        raise DatasetValidationError(
            "Invalid evaluation mode"
        ) from error

    return EvaluationCase(
        case_id=data["case_id"],
        prompt=data["prompt"],
        expected_answer=data["expected_answer"],
        category=data["category"],
        mode=mode,
        min_f1_score=data.get(
            "min_f1_score",
            0.8,
        ),
    )


def load_dataset(
    file_path: str | Path,
) -> list[EvaluationCase]:

    path = Path(file_path)

    try:

        with path.open(
            "r",
            encoding="utf-8",
        ) as file:

            raw_data = json.load(file)

    except (
        OSError,
        UnicodeError,
        json.JSONDecodeError,
    ) as error:

        raise DatasetValidationError(
            "Unable to read evaluation dataset"
        ) from error

    if not isinstance(raw_data, list):

        raise DatasetValidationError(
            "Dataset must contain a JSON array"
        )

    if not raw_data:

        raise DatasetValidationError(
            "Evaluation dataset cannot be empty"
        )

    cases = []

    seen_ids = set()

    for index, item in enumerate(
        raw_data,
        start=1,
    ):

        try:

            case = parse_case(item)

        except DatasetValidationError as error:

            raise DatasetValidationError(
                f"Invalid evaluation case at position {index}"
            ) from error

        normalized_id = (
            case.case_id.strip().casefold()
        )

        if normalized_id in seen_ids:

            raise DatasetValidationError(
                "Duplicate evaluation case ID"
            )

        seen_ids.add(normalized_id)

        cases.append(case)

    return cases


def filter_by_category(
    cases: list[EvaluationCase],
    category: str,
) -> list[EvaluationCase]:

    normalized_category = (
        category.strip().casefold()
    )

    return [
        case
        for case in cases
        if case.category.strip().casefold()
        == normalized_category
    ]
