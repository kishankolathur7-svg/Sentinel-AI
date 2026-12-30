"""P5-local protocols for optional persistence and lifecycle hooks.

These complement (and never duplicate) ``app.core.interfaces`` and
``app.core.repositories``.
"""

from collections.abc import Callable
from typing import Any, Protocol
from uuid import UUID


class CheckpointStore(Protocol):
    """Persists serialized agent checkpoints matching the ``app.checkpoints`` table."""

    def save(self, task_id: UUID, state: dict[str, Any], version: int) -> None: ...

    def load(self, task_id: UUID) -> dict[str, Any] | None: ...


CancelChecker = Callable[[UUID], bool]
