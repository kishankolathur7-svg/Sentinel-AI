
import asyncio
import math
import time

from dataclasses import dataclass
from functools import wraps
from inspect import iscoroutinefunction

from .exceptions import (
    SentinelError,
    RetryExhaustedError,
)


@dataclass(frozen=True)
class RetryConfig:

    max_attempts: int = 3
    initial_delay: float = 1.0
    backoff_multiplier: float = 2.0
    max_delay: float = 10.0

    def __post_init__(self):

        if (
            type(self.max_attempts) is not int
            or self.max_attempts < 1
        ):
            raise ValueError(
                "max_attempts must be a positive integer"
            )

        values = (
            self.initial_delay,
            self.backoff_multiplier,
            self.max_delay,
        )

        if not all(math.isfinite(value) for value in values):
            raise ValueError(
                "Retry settings must be finite"
            )

        if self.initial_delay < 0:
            raise ValueError(
                "initial_delay cannot be negative"
            )

        if self.backoff_multiplier < 1:
            raise ValueError(
                "backoff_multiplier must be at least 1"
            )

        if self.max_delay < self.initial_delay:
            raise ValueError(
                "max_delay cannot be less than initial_delay"
            )


def retry(
    config: RetryConfig | None = None,
    *,
    safe_to_retry: bool = False,
):

    config = config if config is not None else RetryConfig()

    def decorator(func):

        if iscoroutinefunction(func):

            @wraps(func)
            async def async_wrapper(*args, **kwargs):

                delay = config.initial_delay

                for attempt in range(
                    1, config.max_attempts + 1
                ):

                    try:
                        return await func(*args, **kwargs)

                    except SentinelError as error:

                        if not safe_to_retry or not error.retryable:
                            raise

                        if attempt == config.max_attempts:
                            raise RetryExhaustedError() from error

                        await asyncio.sleep(delay)

                        delay = min(
                            delay * config.backoff_multiplier,
                            config.max_delay,
                        )

            return async_wrapper

        @wraps(func)
        def sync_wrapper(*args, **kwargs):

            delay = config.initial_delay

            for attempt in range(
                1, config.max_attempts + 1
            ):

                try:
                    return func(*args, **kwargs)

                except SentinelError as error:

                    if not safe_to_retry or not error.retryable:
                        raise

                    if attempt == config.max_attempts:
                        raise RetryExhaustedError() from error

                    time.sleep(delay)

                    delay = min(
                        delay * config.backoff_multiplier,
                        config.max_delay,
                    )

        return sync_wrapper

    return decorator
