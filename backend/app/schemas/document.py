from enum import StrEnum
from uuid import UUID

from pydantic import Field

from app.schemas.common import Contract, UtcDatetime


class ContentType(StrEnum):
    CSV = "text/csv"
    PDF = "application/pdf"
    TXT = "text/plain"


class Document(Contract):
    id: UUID
    owner_id: UUID
    filename: str = Field(min_length=1, max_length=255)
    content_type: ContentType
    size_bytes: int = Field(gt=0)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    created_at: UtcDatetime
