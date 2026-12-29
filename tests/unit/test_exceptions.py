
import pytest

from backend.app.reliability.exceptions import (
    SentinelError,
    ServiceUnavailableError,
    OperationTimeoutError,
    InvalidResponseError,
    ToolExecutionError,
    RetryExhaustedError,
)


def test_base_exception():

    error = SentinelError()

    assert isinstance(error, Exception)
    assert error.error_code == "SENTINEL_ERROR"
    assert error.retryable is False


@pytest.mark.parametrize(
    "exception_class, expected_code, retryable",
    [
        (
            ServiceUnavailableError,
            "SERVICE_UNAVAILABLE",
            True,
        ),
        (
            OperationTimeoutError,
            "OPERATION_TIMEOUT",
            True,
        ),
        (
            InvalidResponseError,
            "INVALID_RESPONSE",
            False,
        ),
        (
            ToolExecutionError,
            "TOOL_EXECUTION_FAILED",
            False,
        ),
        (
            RetryExhaustedError,
            "RETRY_EXHAUSTED",
            False,
        ),
    ],
)
def test_exception_properties(
    exception_class,
    expected_code,
    retryable
):

    error = exception_class()

    assert isinstance(error, SentinelError)
    assert error.error_code == expected_code
    assert error.retryable is retryable


def test_default_message():

    error = ServiceUnavailableError()

    assert str(error) == (
        "The requested service is temporarily unavailable."
    )


def test_custom_message():

    error = ServiceUnavailableError(
        "Internal connection failed"
    )

    assert str(error) == (
        "Internal connection failed"
    )


def test_exception_dictionary():

    error = OperationTimeoutError()

    assert error.to_dict() == {
        "error_code": "OPERATION_TIMEOUT",
        "message": (
            "The operation exceeded its time limit."
        ),
        "retryable": True,
    }


def test_internal_message_not_exposed():

    error = ServiceUnavailableError(
        "Internal diagnostic information"
    )

    response = error.to_dict()

    assert response["message"] == (
        error.default_message
    )

    assert (
        "Internal diagnostic information"
        not in str(response)
    )


@pytest.mark.parametrize("exception_class", [
    ServiceUnavailableError,
    OperationTimeoutError,
    InvalidResponseError,
    ToolExecutionError,
    RetryExhaustedError,
])
def test_raise_and_catch(exception_class):

    with pytest.raises(SentinelError):
        raise exception_class()


def test_specific_exception():

    with pytest.raises(OperationTimeoutError):
        raise OperationTimeoutError()


def test_exception_chaining():

    with pytest.raises(
        ServiceUnavailableError
    ) as captured:

        try:
            raise ConnectionError(
                "Connection failed"
            )

        except ConnectionError as original_error:

            raise ServiceUnavailableError() from original_error

    assert isinstance(
        captured.value.__cause__,
        ConnectionError
    )


def test_retry_exhausted_not_retryable():

    error = RetryExhaustedError()

    assert error.retryable is False
