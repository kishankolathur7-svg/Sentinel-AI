"""Validate embedding batches before protected persistence."""

from math import isfinite

from app.core.interfaces import EmbeddingResponse
from app.reliability.exceptions import InvalidResponseError


def validate_embedding_batch(
    responses: object,
    expected_count: int,
) -> list[EmbeddingResponse]:
    if type(expected_count) is not int or expected_count <= 0:
        raise ValueError("Invalid expected embedding count")

    if not isinstance(responses, list):
        raise InvalidResponseError()

    if len(responses) != expected_count:
        raise InvalidResponseError()

    dimension = None
    model = None
    mock_mode = None

    for response in responses:
        if not isinstance(response, EmbeddingResponse):
            raise InvalidResponseError()

        vector = response.vector

        if not isinstance(vector, list) or not vector:
            raise InvalidResponseError()

        if any(type(value) not in (int, float) or not isfinite(value) for value in vector):
            raise InvalidResponseError()

        if not any(value != 0 for value in vector):
            raise InvalidResponseError()

        if not isinstance(response.model, str) or not response.model.strip():
            raise InvalidResponseError()

        if type(response.is_mock) is not bool:
            raise InvalidResponseError()

        if dimension is None:
            dimension = len(vector)
            model = response.model
            mock_mode = response.is_mock

        if len(vector) != dimension or response.model != model or response.is_mock != mock_mode:
            raise InvalidResponseError()

    return responses
