
from dataclasses import dataclass
from functools import wraps
from inspect import iscoroutinefunction
from typing import Generic, TypeVar

from .exceptions import (
    ServiceUnavailableError,
    OperationTimeoutError,
    RetryExhaustedError,
)


T = TypeVar("T")


FALLBACK_EXCEPTIONS = (
    ServiceUnavailableError,
    OperationTimeoutError,
    RetryExhaustedError,
)


@dataclass(frozen=True)
class FallbackResult(Generic[T]):

    value: T
    used_fallback: bool
    primary_error_code: str | None = None


def with_fallback(
    fallback_func,
    *,
    safe_to_fallback: bool = False,
):

    if not callable(fallback_func):

        raise TypeError(
            "fallback_func must be callable"
        )

    if type(safe_to_fallback) is not bool:

        raise TypeError(
            "safe_to_fallback must be a boolean"
        )

    def decorator(func):

        if func is fallback_func:

            raise ValueError(
                "Primary and fallback functions "
                "must be different"
            )

        primary_is_async = iscoroutinefunction(func)

        fallback_is_async = iscoroutinefunction(
            fallback_func
        )

        if primary_is_async != fallback_is_async:

            raise TypeError(
                "Primary and fallback functions "
                "must use the same execution style"
            )

        if primary_is_async:

            @wraps(func)
            async def async_wrapper(*args, **kwargs):

                try:

                    value = await func(
                        *args,
                        **kwargs,
                    )

                    return FallbackResult(
                        value=value,
                        used_fallback=False,
                    )

                except FALLBACK_EXCEPTIONS as error:

                    if not safe_to_fallback:
                        raise

                    value = await fallback_func(
                        *args,
                        **kwargs,
                    )

                    return FallbackResult(
                        value=value,
                        used_fallback=True,
                        primary_error_code=error.error_code,
                    )

            return async_wrapper

        @wraps(func)
        def sync_wrapper(*args, **kwargs):

            try:

                value = func(
                    *args,
                    **kwargs,
                )

                return FallbackResult(
                    value=value,
                    used_fallback=False,
                )

            except FALLBACK_EXCEPTIONS as error:

                if not safe_to_fallback:
                    raise

                value = fallback_func(
                    *args,
                    **kwargs,
                )

                return FallbackResult(
                    value=value,
                    used_fallback=True,
                    primary_error_code=error.error_code,
                )

        return sync_wrapper

    return decorator
