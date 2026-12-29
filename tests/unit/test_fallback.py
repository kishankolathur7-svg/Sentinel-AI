
import asyncio

import pytest

from unittest.mock import Mock, AsyncMock

from backend.app.reliability.fallback import (
    FallbackResult,
    with_fallback,
)

from backend.app.reliability.exceptions import (
    ServiceUnavailableError,
    OperationTimeoutError,
    RetryExhaustedError,
    InvalidResponseError,
    ToolExecutionError,
)

from backend.app.reliability.retry import (
    RetryConfig,
    retry,
)

from backend.app.reliability.timeout import (
    TimeoutConfig,
    with_timeout,
)


def test_fallback_result():

    result = FallbackResult(
        value="Success",
        used_fallback=False,
    )

    assert result.value == "Success"
    assert result.used_fallback is False
    assert result.primary_error_code is None


def test_primary_success():

    backup = Mock(return_value="Backup")

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    def primary():
        return "Primary"

    result = primary()

    assert result.value == "Primary"
    assert result.used_fallback is False

    backup.assert_not_called()


@pytest.mark.parametrize(
    "error_class, error_code",
    [
        (
            ServiceUnavailableError,
            "SERVICE_UNAVAILABLE",
        ),
        (
            OperationTimeoutError,
            "OPERATION_TIMEOUT",
        ),
        (
            RetryExhaustedError,
            "RETRY_EXHAUSTED",
        ),
    ],
)
def test_eligible_fallback(
    error_class,
    error_code,
):

    backup = Mock(return_value="Backup")

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    def primary():
        raise error_class()

    result = primary()

    assert result.value == "Backup"
    assert result.used_fallback is True
    assert result.primary_error_code == error_code

    backup.assert_called_once()


@pytest.mark.parametrize("error_class", [
    InvalidResponseError,
    ToolExecutionError,
    PermissionError,
    ValueError,
])
def test_ineligible_fallback(error_class):

    backup = Mock(return_value="Backup")

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    def primary():
        raise error_class()

    with pytest.raises(error_class):
        primary()

    backup.assert_not_called()


def test_fallback_disabled_by_default():

    backup = Mock(return_value="Backup")

    @with_fallback(backup)
    def primary():
        raise ServiceUnavailableError()

    with pytest.raises(ServiceUnavailableError):
        primary()

    backup.assert_not_called()


def test_fallback_failure():

    backup = Mock(
        side_effect=OperationTimeoutError()
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    def primary():
        raise ServiceUnavailableError()

    with pytest.raises(
        OperationTimeoutError
    ) as captured:

        primary()

    assert isinstance(
        captured.value.__context__,
        ServiceUnavailableError,
    )

    backup.assert_called_once()


def test_function_arguments():

    backup = Mock(return_value="Backup")

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    def primary(a, b=0):
        raise ServiceUnavailableError()

    result = primary(5, b=10)

    assert result.used_fallback is True

    backup.assert_called_once_with(
        5,
        b=10,
    )


def test_function_metadata():

    def backup():
        return "Backup"

    @with_fallback(backup)
    def generate_report():
        """Generate a report."""
        return "Report"

    assert generate_report.__name__ == (
        "generate_report"
    )

    assert generate_report.__doc__ == (
        "Generate a report."
    )


def test_invalid_fallback_function():

    with pytest.raises(TypeError):
        with_fallback("Not a function")


def test_invalid_fallback_flag():

    def backup():
        return "Backup"

    with pytest.raises(TypeError):

        with_fallback(
            backup,
            safe_to_fallback="yes",
        )


def test_same_function_rejected():

    def primary():
        return "Primary"

    with pytest.raises(ValueError):

        with_fallback(primary)(primary)


def test_async_primary_sync_fallback():

    def backup():
        return "Backup"

    with pytest.raises(TypeError):

        @with_fallback(backup)
        async def primary():
            return "Primary"


def test_sync_primary_async_fallback():

    async def backup():
        return "Backup"

    with pytest.raises(TypeError):

        @with_fallback(backup)
        def primary():
            return "Primary"


@pytest.mark.asyncio
async def test_async_primary_success():

    backup = AsyncMock(
        return_value="Backup"
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    async def primary():
        return "Primary"

    result = await primary()

    assert result.value == "Primary"
    assert result.used_fallback is False

    backup.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_fallback_success():

    backup = AsyncMock(
        return_value="Backup"
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    async def primary():
        raise ServiceUnavailableError()

    result = await primary()

    assert result.value == "Backup"
    assert result.used_fallback is True

    assert result.primary_error_code == (
        "SERVICE_UNAVAILABLE"
    )

    backup.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_fallback_failure():

    backup = AsyncMock(
        side_effect=OperationTimeoutError()
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    async def primary():
        raise ServiceUnavailableError()

    with pytest.raises(OperationTimeoutError):

        await primary()

    backup.assert_awaited_once()


@pytest.mark.asyncio
async def test_async_cancellation():

    backup = AsyncMock(
        return_value="Backup"
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    async def primary():
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):

        await primary()

    backup.assert_not_awaited()


@pytest.mark.asyncio
async def test_async_fallback_disabled():

    backup = AsyncMock(
        return_value="Backup"
    )

    @with_fallback(backup)
    async def primary():
        raise ServiceUnavailableError()

    with pytest.raises(ServiceUnavailableError):

        await primary()

    backup.assert_not_awaited()


def test_fallback_after_retry_exhaustion():

    calls = 0

    backup = Mock(return_value="Backup")

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    @retry(
        RetryConfig(
            max_attempts=3,
            initial_delay=0,
        ),
        safe_to_retry=True,
    )
    def primary():

        nonlocal calls

        calls += 1

        raise ServiceUnavailableError()

    result = primary()

    assert calls == 3
    assert result.value == "Backup"
    assert result.used_fallback is True

    assert result.primary_error_code == (
        "RETRY_EXHAUSTED"
    )

    backup.assert_called_once()


@pytest.mark.asyncio
async def test_fallback_after_timeout():

    backup = AsyncMock(
        return_value="Backup"
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def primary():

        await asyncio.sleep(10)

    result = await primary()

    assert result.value == "Backup"
    assert result.used_fallback is True

    assert result.primary_error_code == (
        "OPERATION_TIMEOUT"
    )

    backup.assert_awaited_once()


@pytest.mark.asyncio
async def test_complete_reliability_workflow():

    calls = 0

    backup = AsyncMock(
        return_value="Backup response"
    )

    @with_fallback(
        backup,
        safe_to_fallback=True,
    )
    @retry(
        RetryConfig(
            max_attempts=3,
            initial_delay=0,
        ),
        safe_to_retry=True,
    )
    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def primary():

        nonlocal calls

        calls += 1

        await asyncio.sleep(10)

    result = await primary()

    assert calls == 3

    assert result.value == "Backup response"
    assert result.used_fallback is True

    assert result.primary_error_code == (
        "RETRY_EXHAUSTED"
    )

    backup.assert_awaited_once()
