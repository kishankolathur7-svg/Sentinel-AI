
import asyncio

import pytest

from unittest.mock import Mock, AsyncMock

from backend.app.reliability.retry import (
    RetryConfig,
    retry,
)

from backend.app.reliability.exceptions import (
    ServiceUnavailableError,
    OperationTimeoutError,
    InvalidResponseError,
    ToolExecutionError,
    RetryExhaustedError,
)


@pytest.fixture
def mock_sleep(monkeypatch):

    sleeper = Mock()

    monkeypatch.setattr(
        "backend.app.reliability.retry.time.sleep",
        sleeper,
    )

    return sleeper


def test_default_configuration():

    config = RetryConfig()

    assert config.max_attempts == 3
    assert config.initial_delay == 1.0
    assert config.backoff_multiplier == 2.0
    assert config.max_delay == 10.0


@pytest.mark.parametrize("settings", [
    {"max_attempts": 0},
    {"max_attempts": -1},
    {"max_attempts": 2.5},
    {"initial_delay": -1},
    {"backoff_multiplier": 0.5},
    {"max_delay": 0.5},
    {"initial_delay": float("nan")},
])
def test_invalid_configuration(settings):

    with pytest.raises(ValueError):
        RetryConfig(**settings)


def test_success_on_first_attempt(mock_sleep):

    operation = Mock(return_value="Success")

    wrapped = retry(
        safe_to_retry=True
    )(operation)

    assert wrapped() == "Success"
    assert operation.call_count == 1

    mock_sleep.assert_not_called()


def test_success_after_retry(mock_sleep):

    operation = Mock(
        side_effect=[
            ServiceUnavailableError(),
            "Success",
        ]
    )

    wrapped = retry(
        safe_to_retry=True
    )(operation)

    assert wrapped() == "Success"
    assert operation.call_count == 2

    mock_sleep.assert_called_once_with(1.0)


def test_retry_exhaustion(mock_sleep):

    operation = Mock(
        side_effect=ServiceUnavailableError()
    )

    wrapped = retry(
        safe_to_retry=True
    )(operation)

    with pytest.raises(
        RetryExhaustedError
    ) as captured:

        wrapped()

    assert operation.call_count == 3

    assert isinstance(
        captured.value.__cause__,
        ServiceUnavailableError,
    )

    assert mock_sleep.call_count == 2


def test_exponential_backoff(mock_sleep):

    operation = Mock(
        side_effect=ServiceUnavailableError()
    )

    config = RetryConfig(max_attempts=4)

    wrapped = retry(
        config,
        safe_to_retry=True,
    )(operation)

    with pytest.raises(RetryExhaustedError):
        wrapped()

    delays = [
        call.args[0]
        for call in mock_sleep.call_args_list
    ]

    assert delays == [1.0, 2.0, 4.0]


def test_maximum_delay(mock_sleep):

    operation = Mock(
        side_effect=ServiceUnavailableError()
    )

    config = RetryConfig(
        max_attempts=5,
        initial_delay=1.0,
        backoff_multiplier=2.0,
        max_delay=3.0,
    )

    wrapped = retry(
        config,
        safe_to_retry=True,
    )(operation)

    with pytest.raises(RetryExhaustedError):
        wrapped()

    delays = [
        call.args[0]
        for call in mock_sleep.call_args_list
    ]

    assert delays == [1.0, 2.0, 3.0, 3.0]


@pytest.mark.parametrize("error_class", [
    InvalidResponseError,
    ToolExecutionError,
    RetryExhaustedError,
])
def test_non_retryable_exception(
    mock_sleep,
    error_class,
):

    operation = Mock(
        side_effect=error_class()
    )

    wrapped = retry(
        safe_to_retry=True
    )(operation)

    with pytest.raises(error_class):
        wrapped()

    assert operation.call_count == 1

    mock_sleep.assert_not_called()


def test_unexpected_exception(mock_sleep):

    operation = Mock(
        side_effect=ValueError("Unexpected error")
    )

    wrapped = retry(
        safe_to_retry=True
    )(operation)

    with pytest.raises(ValueError):
        wrapped()

    assert operation.call_count == 1

    mock_sleep.assert_not_called()


def test_retry_disabled_by_default(mock_sleep):

    operation = Mock(
        side_effect=ServiceUnavailableError()
    )

    wrapped = retry()(operation)

    with pytest.raises(ServiceUnavailableError):
        wrapped()

    assert operation.call_count == 1

    mock_sleep.assert_not_called()


def test_function_arguments(mock_sleep):

    @retry(safe_to_retry=True)
    def add(a, b=0):
        return a + b

    assert add(5, b=10) == 15


def test_function_metadata():

    @retry(safe_to_retry=True)
    def generate_report():
        """Generate a report."""
        return "Report"

    assert generate_report.__name__ == (
        "generate_report"
    )

    assert generate_report.__doc__ == (
        "Generate a report."
    )


def test_single_attempt(mock_sleep):

    operation = Mock(
        side_effect=ServiceUnavailableError()
    )

    config = RetryConfig(max_attempts=1)

    wrapped = retry(
        config,
        safe_to_retry=True,
    )(operation)

    with pytest.raises(RetryExhaustedError):
        wrapped()

    assert operation.call_count == 1

    mock_sleep.assert_not_called()


@pytest.mark.asyncio
async def test_async_success(monkeypatch):

    sleeper = AsyncMock()

    monkeypatch.setattr(
        "backend.app.reliability.retry.asyncio.sleep",
        sleeper,
    )

    operation = AsyncMock(
        return_value="Success"
    )

    @retry(safe_to_retry=True)
    async def task():
        return await operation()

    assert await task() == "Success"
    assert operation.await_count == 1

    sleeper.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_retry(monkeypatch):

    sleeper = AsyncMock()

    monkeypatch.setattr(
        "backend.app.reliability.retry.asyncio.sleep",
        sleeper,
    )

    operation = AsyncMock(
        side_effect=[
            OperationTimeoutError(),
            "Success",
        ]
    )

    @retry(safe_to_retry=True)
    async def task():
        return await operation()

    assert await task() == "Success"
    assert operation.await_count == 2

    sleeper.assert_awaited_once_with(1.0)


@pytest.mark.asyncio
async def test_async_exhaustion(monkeypatch):

    sleeper = AsyncMock()

    monkeypatch.setattr(
        "backend.app.reliability.retry.asyncio.sleep",
        sleeper,
    )

    operation = AsyncMock(
        side_effect=ServiceUnavailableError()
    )

    @retry(safe_to_retry=True)
    async def task():
        return await operation()

    with pytest.raises(RetryExhaustedError):
        await task()

    assert operation.await_count == 3
    assert sleeper.await_count == 2


@pytest.mark.asyncio
async def test_async_cancellation(monkeypatch):

    sleeper = AsyncMock()

    monkeypatch.setattr(
        "backend.app.reliability.retry.asyncio.sleep",
        sleeper,
    )

    operation = AsyncMock(
        side_effect=asyncio.CancelledError()
    )

    @retry(safe_to_retry=True)
    async def task():
        return await operation()

    with pytest.raises(asyncio.CancelledError):
        await task()

    assert operation.await_count == 1

    sleeper.assert_not_awaited()
