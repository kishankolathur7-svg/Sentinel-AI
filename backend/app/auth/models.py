from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    USER = "user"
    AUDITOR = "auditor"
    ADMIN = "admin"


@dataclass(frozen=True)
class CurrentUser:
    """The logged-in user. Built only from a verified token."""

    id: UUID
    role: Role
