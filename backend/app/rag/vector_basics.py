"""Basic mathematical operations for working with vectors."""

import math


def calculate_dot_product(
    vector_a: list[float],
    vector_b: list[float],
) -> float:
    """Calculate the dot product of two vectors."""

    if len(vector_a) != len(vector_b):
        raise ValueError("Vectors must have the same dimensions")

    return sum(a * b for a, b in zip(vector_a, vector_b, strict=True))


def calculate_cosine_similarity(
    vector_a: list[float],
    vector_b: list[float],
) -> float:
    """Calculate cosine similarity between two vectors."""

    if len(vector_a) != len(vector_b):
        raise ValueError("Vectors must have the same dimensions")

    if not vector_a:
        raise ValueError("Vectors cannot be empty")

    magnitude_a = math.sqrt(sum(value**2 for value in vector_a))
    magnitude_b = math.sqrt(sum(value**2 for value in vector_b))

    if magnitude_a == 0 or magnitude_b == 0:
        raise ValueError("Zero vectors cannot be compared")

    dot_product = calculate_dot_product(vector_a, vector_b)

    return dot_product / (magnitude_a * magnitude_b)


if __name__ == "__main__":
    vector_a = [0.8, 0.4, 0.2]
    vector_b = [0.7, 0.5, 0.1]

    similarity = calculate_cosine_similarity(vector_a, vector_b)

    print("Cosine similarity:", similarity)
