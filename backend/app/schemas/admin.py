"""What the admin dashboard shows: accounts and numbers, never anyone's work."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import StringConstraints

from app.auth.models import Role
from app.schemas.common import Contract, UtcDatetime
from app.schemas.document import DocumentStatus

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True,
        to_lower=True,
        max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]


class RoleChange(Contract):
    email: Email
    # "user" takes other roles away.
    role: Role


class Person(Contract):
    id: UUID
    email: str | None
    name: str | None
    role: Role
    is_you: bool
    last_login_at: UtcDatetime | None
    # How many tasks this person made since `from`.
    tasks: int


class PersonPage(Contract):
    items: list[Person]
    next_cursor: str | None


class WaitingRole(Contract):
    """An email that was given a role, but the role does not work yet."""

    email: str
    role: Role
    # True: this person signed up, but did not confirm the email.
    has_account: bool


class LatestLogin(Contract):
    id: UUID
    # The email, if this person has no name.
    name: str
    last_login_at: UtcDatetime


class SystemInfo(Contract):
    storage: Literal["memory", "postgres"]
    # Null means the pretend AI.
    ai_model: str | None
    dev_login_enabled: bool


class AdminOverview(Contract):
    # How many people have an account.
    people: int
    # How many people logged in since the last of the 7 days began.
    logged_in_today: int
    # The newest first.
    latest_logins: list[LatestLogin]
    # Everyone's tasks on each of the 7 days that start at `from`.
    tasks_per_day: list[int]
    # Everyone's files. A status that no file has is left out.
    documents: dict[DocumentStatus, int]
    waiting: list[WaitingRole]
    system: SystemInfo
