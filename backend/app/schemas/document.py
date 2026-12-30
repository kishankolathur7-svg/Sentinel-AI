from enum import StrEnum
from uuid import UUID

from pydantic import Field

from app.schemas.common import Contract, UtcDatetime
from app.schemas.error import ErrorDetail


class ContentType(StrEnum):
    CSV = "text/csv"
    PDF = "application/pdf"
    TXT = "text/plain"


class DocumentStatus(StrEnum):
    """How far the AI got with reading a file."""

    UNREAD = "UNREAD"  # waiting, being read, or added before the status was recorded
    READY = "READY"
    FAILED = "FAILED"


class Document(Contract):
    id: UUID
    owner_id: UUID
    filename: str = Field(min_length=1, max_length=255)
    content_type: ContentType
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    status: DocumentStatus
    # Why the file could not be read. Only set when the status is FAILED.
    error: ErrorDetail | None
    created_at: UtcDatetime


class DocumentPage(Contract):
    items: list[Document]
    # Send this back as `cursor` to get the next page. Null means there are no more.
    next_cursor: str | None
