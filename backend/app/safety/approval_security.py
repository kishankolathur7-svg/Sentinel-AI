"""Trusted approval binding and atomic consumption contracts."""

import json
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any, Protocol
from uuid import UUID


def _validate_json(value: Any, depth: int = 0) -> None:
    if depth > 64:
        raise ValueError("Arguments exceed nesting limit")

    if value is None or type(value) in (str, bool, int, float):
        return

    if type(value) is list:
        for item in value:
            _validate_json(item, depth + 1)
        return

    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise ValueError("Argument keys must be strings")
            _validate_json(item, depth + 1)
        return

    raise ValueError("Unsupported argument type")


def canonical_argument_hash(arguments: dict[str, Any]) -> str:
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")

    _validate_json(arguments)

    encoded = json.dumps(
        arguments,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")

    return sha256(encoded).hexdigest()


@dataclass(frozen=True)
class ApprovalBinding:
    actor_id: UUID
    task_id: UUID
    tool_name: str
    argument_hash: str

    @classmethod
    def create(
        cls,
        *,
        actor_id: UUID,
        task_id: UUID,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> "ApprovalBinding":
        if not tool_name or tool_name != tool_name.strip():
            raise ValueError("Invalid tool name")

        return cls(
            actor_id=actor_id,
            task_id=task_id,
            tool_name=tool_name,
            argument_hash=canonical_argument_hash(arguments),
        )


class ApprovalConsumer(Protocol):
    def consume(
        self,
        approval_id: UUID,
        binding: ApprovalBinding,
        *,
        now: datetime,
    ) -> bool:
        """Atomically consume a matching, authorized approval."""
        ...
