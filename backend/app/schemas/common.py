"""Small building blocks shared by every contract."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict


def utc_now() -> datetime:
    return datetime.now(UTC)


# A date-time that must include a timezone and is always converted to UTC.
# In JSON it looks like "2026-01-31T09:30:00Z".
UtcDatetime = Annotated[AwareDatetime, AfterValidator(lambda value: value.astimezone(UTC))]


class Contract(BaseModel):
    """Base for shared contracts. Unknown fields are rejected, so typos are caught early.

    A field written as `X | None` with no default is required but may be null.
    That keeps every field visible in the JSON.
    """

    model_config = ConfigDict(extra="forbid")
