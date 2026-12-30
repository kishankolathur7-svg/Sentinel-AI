"""Opt-in embedding retries and cooperative monotonic deadlines."""

import math
import time

from app.core.interfaces import Embedder, EmbeddingResponse
from app.reliability.exceptions import OperationTimeoutError, RetryExhaustedError, SentinelError
from app.reliability.reliable_embedder import ReliableEmbedder
from app.reliability.retry import RetryConfig


class ExecutionDeadline:
    def __init__(self, seconds: float) -> None:
        if isinstance(seconds, bool) or not math.isfinite(seconds) or seconds <= 0:
            raise ValueError("Deadline must be positive and finite")
        self._end = time.monotonic() + seconds

    def remaining(self) -> float:
        return max(0.0, self._end - time.monotonic())

    def check(self) -> None:
        if self.remaining() <= 0:
            raise OperationTimeoutError()


class BoundedEmbedder:
    def __init__(
        self,
        provider: Embedder,
        *,
        enable_retry: bool = False,
        config: RetryConfig | None = None,
        deadline: ExecutionDeadline | None = None,
    ) -> None:
        if type(enable_retry) is not bool:
            raise ValueError("Retry flag must be boolean")
        self.provider = ReliableEmbedder(provider)
        self.enable_retry = enable_retry
        self.config = config or RetryConfig()
        self.deadline = deadline

    def embed(self, text: str) -> EmbeddingResponse:
        delay = self.config.initial_delay
        attempts = self.config.max_attempts if self.enable_retry else 1
        for attempt in range(attempts):
            if self.deadline:
                self.deadline.check()
            try:
                result = self.provider.embed(text)
            except SentinelError as error:
                if self.deadline:
                    self.deadline.check()
                if not self.enable_retry or not error.retryable:
                    raise
                if attempt + 1 == attempts:
                    raise RetryExhaustedError() from None
                if self.deadline and delay >= self.deadline.remaining():
                    raise OperationTimeoutError() from None
                time.sleep(delay)
                delay = min(delay * self.config.backoff_multiplier, self.config.max_delay)
            else:
                if self.deadline:
                    self.deadline.check()
                return result
        raise RetryExhaustedError()
