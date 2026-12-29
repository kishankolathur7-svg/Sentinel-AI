
import asyncio
import math

from dataclasses import dataclass
from functools import wraps
from inspect import iscoroutinefunction

from .exceptions import OperationTimeoutError


@dataclass(frozen=True)
class TimeoutConfig:

    timeout_seconds: float = 30.0

    def __post_init__(self):

        if (
            isinstance(self.timeout_seconds, bool)
            or not isinstance(
                self.timeout_seconds,
                (int, float),
            )
        ):
            raise ValueError(
                "timeout_seconds must be a number"
            )

        if not math.isfinite(self.timeout_seconds):
            raise ValueError(
                "timeout_seconds must be finite"
            )

        if self.timeout_seconds <= 0:
            raise ValueError(
                "timeout_seconds must be positive"
            )


def with_timeout(
    config: TimeoutConfig | None = None,
):

    config = (
        config
        if config is not None
        else TimeoutConfig()
    )

    def decorator(func):

        if not iscoroutinefunction(func):
            raise TypeError(
                "with_timeout requires an async function"
            )

        @wraps(func)
        async def wrapper(*args, **kwargs):

            timeout_context = asyncio.timeout(
                config.timeout_seconds
            )

            try:

                async with timeout_context:

                    result = await func(
                        *args,
                        **kwargs,
                    )

            except TimeoutError as error:

                if timeout_context.expired():

                    raise OperationTimeoutError(
                        f"Operation exceeded "
                        f"{config.timeout_seconds} seconds"
                    ) from error

                raise

            if timeout_context.expired():

                raise OperationTimeoutError(
                    "Operation exceeded its deadline"
                )

            return result

        return wrapper

    return decorator
