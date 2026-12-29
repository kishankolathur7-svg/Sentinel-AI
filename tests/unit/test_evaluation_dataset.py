import json
from pathlib import Path

import pytest
from backend.app.evaluation.dataset import (
    DatasetValidationError,
    EvaluationCase,
    filter_by_category,
    load_dataset,
    parse_case,
)
from backend.app.evaluation.evaluator import (
    EvaluationMode,
    ResponseEvaluator,
)


@pytest.fixture
def valid_case():

    return {
        "case_id": "eval_001",
        "prompt": "What is the capital of India?",
        "expected_answer": "New Delhi",
        "category": "general_knowledge",
        "mode": "exact_match",
        "min_f1_score": 0.8,
    }


def write_dataset(tmp_path, data):

    path = tmp_path / "benchmark.json"

    path.write_text(
        json.dumps(data),
        encoding="utf-8",
    )

    return path


def test_parse_valid_case(valid_case):

    case = parse_case(valid_case)

    assert isinstance(case, EvaluationCase)

    assert case.case_id == "eval_001"

    assert case.expected_answer == "New Delhi"

    assert case.mode == EvaluationMode.EXACT_MATCH


def test_default_threshold(valid_case):

    valid_case.pop("min_f1_score")

    case = parse_case(valid_case)

    assert case.min_f1_score == 0.8


def test_get_config(valid_case):

    case = parse_case(valid_case)

    config = case.get_config()

    assert config.mode == EvaluationMode.EXACT_MATCH

    assert config.min_f1_score == 0.8


@pytest.mark.parametrize(
    "field",
    [
        "case_id",
        "prompt",
        "expected_answer",
        "category",
        "mode",
    ],
)
def test_missing_required_field(valid_case, field):

    valid_case.pop(field)

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


@pytest.mark.parametrize(
    "field",
    [
        "case_id",
        "prompt",
        "expected_answer",
        "category",
    ],
)
def test_empty_field(valid_case, field):

    valid_case[field] = "   "

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


@pytest.mark.parametrize(
    "field",
    [
        "case_id",
        "prompt",
        "expected_answer",
        "category",
    ],
)
def test_invalid_field_type(valid_case, field):

    valid_case[field] = 123

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


def test_expected_answer_without_tokens(valid_case):

    valid_case["expected_answer"] = "!!!"

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


def test_invalid_mode(valid_case):

    valid_case["mode"] = "unknown"

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


@pytest.mark.parametrize(
    "value",
    [
        0,
        -0.5,
        1.5,
        True,
        "0.8",
        None,
        float("nan"),
        float("inf"),
    ],
)
def test_invalid_threshold(valid_case, value):

    valid_case["min_f1_score"] = value

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


def test_unknown_field(valid_case):

    valid_case["unexpected_field"] = "value"

    with pytest.raises(DatasetValidationError):
        parse_case(valid_case)


@pytest.mark.parametrize(
    "value",
    [
        None,
        123,
        "invalid",
        [],
    ],
)
def test_invalid_case_structure(value):

    with pytest.raises(DatasetValidationError):
        parse_case(value)


def test_load_valid_dataset(tmp_path, valid_case):

    path = write_dataset(
        tmp_path,
        [valid_case],
    )

    cases = load_dataset(path)

    assert len(cases) == 1

    assert cases[0].case_id == "eval_001"


def test_missing_file(tmp_path):

    path = tmp_path / "missing.json"

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_invalid_json(tmp_path):

    path = tmp_path / "invalid.json"

    path.write_text(
        "{invalid json",
        encoding="utf-8",
    )

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_invalid_dataset_structure(tmp_path):

    path = write_dataset(
        tmp_path,
        {"case_id": "eval_001"},
    )

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_empty_dataset(tmp_path):

    path = write_dataset(tmp_path, [])

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_duplicate_case_ids(tmp_path, valid_case):

    path = write_dataset(
        tmp_path,
        [valid_case, valid_case],
    )

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_normalized_duplicate_ids(
    tmp_path,
    valid_case,
):

    second_case = {
        **valid_case,
        "case_id": " EVAL_001 ",
    }

    path = write_dataset(
        tmp_path,
        [valid_case, second_case],
    )

    with pytest.raises(DatasetValidationError):
        load_dataset(path)


def test_invalid_case_position(
    tmp_path,
    valid_case,
):

    path = write_dataset(
        tmp_path,
        [valid_case, {}],
    )

    with pytest.raises(
        DatasetValidationError,
        match="position 2",
    ):
        load_dataset(path)


def test_filter_by_category(valid_case):

    first_case = parse_case(valid_case)

    second_case = parse_case(
        {
            **valid_case,
            "case_id": "eval_002",
            "category": "programming",
        }
    )

    result = filter_by_category(
        [first_case, second_case],
        " GENERAL_KNOWLEDGE ",
    )

    assert result == [first_case]


def test_filter_no_matches(valid_case):

    case = parse_case(valid_case)

    result = filter_by_category(
        [case],
        "unknown",
    )

    assert result == []


def test_evaluator_integration(valid_case):

    case = parse_case(valid_case)

    evaluator = ResponseEvaluator(case.get_config())

    result = evaluator.evaluate(
        expected=case.expected_answer,
        actual="New Delhi",
    )

    assert result.passed is True


def test_real_benchmark_dataset():

    project_root = Path(__file__).resolve().parents[2]

    path = project_root / "datasets" / "evaluation" / "benchmark.json"

    cases = load_dataset(path)

    assert len(cases) == 10

    assert len({case.case_id for case in cases}) == 10

    assert {case.mode for case in cases} == {
        EvaluationMode.EXACT_MATCH,
        EvaluationMode.TOKEN_F1,
    }
