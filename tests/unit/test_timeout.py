
import asyncio

import pytest

from backend.app.reliability.timeout import (
    TimeoutConfig,
    with_timeout,
)

from backend.app.reliability.exceptions import (
    OperationTimeoutError,
    RetryExhaustedError,
)

from backend.app.reliability.retry import (
    RetryConfig,
    retry,
)


def test_default_configuration():

    config = TimeoutConfig()

    assert config.timeout_seconds == 30.0


@pytest.mark.parametrize("value", [
    1,
    0.5,
    60,
])
def test_valid_configuration(value):

    config = TimeoutConfig(
        timeout_seconds=value
    )

    assert config.timeout_seconds == value


@pytest.mark.parametrize("value", [
    0,
    -1,
    float("inf"),
    float("-inf"),
    float("nan"),
    True,
    "5",
    None,
])
def test_invalid_configuration(value):

    with pytest.raises(ValueError):

        TimeoutConfig(
            timeout_seconds=value
        )


def test_sync_function_rejected():

    with pytest.raises(TypeError):

        @with_timeout()
        def sync_task():
            return "Success"


@pytest.mark.asyncio
async def test_successful_operation():

    @with_timeout(
        TimeoutConfig(timeout_seconds=1)
    )
    async def task():

        await asyncio.sleep(0)

        return "Success"

    assert await task() == "Success"


@pytest.mark.asyncio
async def test_operation_timeout():

    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def task():

        await asyncio.sleep(10)

    with pytest.raises(OperationTimeoutError):

        await task()


@pytest.mark.asyncio
async def test_timeout_exception_chaining():

    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def task():

        await asyncio.sleep(10)

    with pytest.raises(
        OperationTimeoutError
    ) as captured:

        await task()

    assert isinstance(
        captured.value.__cause__,
        TimeoutError,
    )


@pytest.mark.asyncio
async def test_function_arguments():

    @with_timeout()
    async def add(a, b=0):

        return a + b

    assert await add(5, b=10) == 15


def test_function_metadata():

    @with_timeout()
    async def generate_report():
        """Generate a report."""

        return "Report"

    assert generate_report.__name__ == (
        "generate_report"
    )

    assert generate_report.__doc__ == (
        "Generate a report."
    )


@pytest.mark.asyncio
async def test_unexpected_exception():

    @with_timeout()
    async def task():

        raise ValueError("Unexpected error")

    with pytest.raises(ValueError):

        await task()


@pytest.mark.asyncio
async def test_internal_timeout_error():

    @with_timeout()
    async def task():

        raise TimeoutError(
            "Internal service timeout"
        )

    with pytest.raises(TimeoutError):

        await task()


@pytest.mark.asyncio
async def test_external_cancellation():

    started = asyncio.Event()

    @with_timeout()
    async def task():

        started.set()

        await asyncio.sleep(10)

    running_task = asyncio.create_task(task())

    await started.wait()

    running_task.cancel()

    with pytest.raises(asyncio.CancelledError):

        await running_task


@pytest.mark.asyncio
async def test_cleanup_after_timeout():

    cleaned_up = False

    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def task():

        nonlocal cleaned_up

        try:

            await asyncio.sleep(10)

        finally:

            cleaned_up = True

    with pytest.raises(OperationTimeoutError):

        await task()

    assert cleaned_up is True


@pytest.mark.asyncio
async def test_suppressed_cancellation():

    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def task():

        try:

            await asyncio.sleep(10)

        except asyncio.CancelledError:

            return "Late result"

    with pytest.raises(OperationTimeoutError):

        await task()


@pytest.mark.asyncio
async def test_retry_after_timeout():

    calls = 0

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
    async def task():

        nonlocal calls

        calls += 1

        if calls == 1:

            await asyncio.sleep(10)

        return "Success"

    assert await task() == "Success"

    assert calls == 2


@pytest.mark.asyncio
async def test_retry_exhaustion_after_timeout():

    calls = 0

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
    async def task():

        nonlocal calls

        calls += 1

        await asyncio.sleep(10)

    with pytest.raises(
        RetryExhaustedError
    ) as captured:

        await task()

    assert calls == 3

    assert isinstance(
        captured.value.__cause__,
        OperationTimeoutError,
    )


@pytest.mark.asyncio
async def test_unsafe_operation_not_retried():

    calls = 0

    @retry(
        RetryConfig(initial_delay=0)
    )
    @with_timeout(
        TimeoutConfig(timeout_seconds=0.01)
    )
    async def task():

        nonlocal calls

        calls += 1

        await asyncio.sleep(10)

    with pytest.raises(OperationTimeoutError):

        await task()

    assert calls == 1
