import math

import pytest

from app.rag.vector_basics import (
    calculate_cosine_similarity,
    calculate_dot_product,
)


def test_calculate_dot_product():
    result = calculate_dot_product(
        [1.0, 2.0, 3.0],
        [4.0, 5.0, 6.0],
    )

    assert result == 32.0


def test_calculate_cosine_similarity():
    result = calculate_cosine_similarity(
        [1.0, 0.0, 0.0],
        [1.0, 0.0, 0.0],
    )

    assert result == pytest.approx(1.0)


def test_cosine_similarity_perpendicular_vectors():
    result = calculate_cosine_similarity(
        [1.0, 0.0],
        [0.0, 1.0],
    )

    assert result == pytest.approx(0.0)


def test_dot_product_rejects_different_dimensions():
    with pytest.raises(ValueError, match="same dimensions"):
        calculate_dot_product([1.0, 2.0], [1.0])


def test_cosine_similarity_rejects_empty_vectors():
    with pytest.raises(ValueError, match="cannot be empty"):
        calculate_cosine_similarity([], [])


def test_cosine_similarity_rejects_zero_vectors():
    with pytest.raises(ValueError, match="Zero vectors"):
        calculate_cosine_similarity(
            [0.0, 0.0],
            [1.0, 0.0],
        )


def test_cosine_similarity_rejects_different_dimensions():
    with pytest.raises(ValueError, match="same dimensions"):
        calculate_cosine_similarity(
            [1.0, 2.0],
            [1.0],
        )


@pytest.mark.parametrize("invalid_value", [math.nan, math.inf, -math.inf])
def test_cosine_similarity_rejects_invalid_values(invalid_value):
    with pytest.raises(ValueError, match="finite values"):
        calculate_cosine_similarity(
            [1.0, invalid_value],
            [1.0, 2.0],
        )


@pytest.mark.parametrize("invalid_value", [math.nan, math.inf, -math.inf])
def test_dot_product_rejects_invalid_values(invalid_value):
    with pytest.raises(ValueError, match="finite values"):
        calculate_dot_product(
            [1.0, invalid_value],
            [1.0, 2.0],
        )
