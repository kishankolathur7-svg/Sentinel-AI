import hashlib
import re
from pathlib import PurePosixPath
from uuid import UUID, uuid4

from fastapi import APIRouter, UploadFile

from app.api.dependencies import Reader, Repos, TraceId
from app.api.middleware import file_too_large
from app.auth.dependencies import User
from app.core.audit import new_audit_event
from app.core.errors import ApiError, not_found
from app.schemas.common import utc_now
from app.schemas.document import ContentType, Document

router = APIRouter(prefix="/documents", tags=["documents"])

MAX_FILE_BYTES = 10 * 1024 * 1024
TYPES_BY_EXTENSION = {
    ".csv": ContentType.CSV,
    ".pdf": ContentType.PDF,
    ".txt": ContentType.TXT,
}


@router.post("", status_code=201)
def upload_document(
    file: UploadFile, user: User, repos: Repos, reader: Reader, trace_id: TraceId
) -> Document:
    """Upload one CSV, PDF or TXT file of up to 10 MB. The AI reads it after the answer."""
    filename = _clean_filename(file.filename or "")
    content = file.file.read(MAX_FILE_BYTES + 1)
    if len(content) > MAX_FILE_BYTES:
        raise file_too_large()
    if not content:
        raise ApiError(422, "FILE_EMPTY", "The file is empty")

    document = Document(
        id=uuid4(),
        owner_id=user.id,
        filename=filename,
        content_type=_detect_type(filename, content),
        size_bytes=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        created_at=utc_now(),
    )
    repos.files.save(document.id, content)
    repos.documents.add(document)
    repos.audit.add(
        new_audit_event(
            "document.uploaded",
            actor_id=user.id,
            trace_id=trace_id,
            document_id=document.id,
            details={"sha256": document.sha256, "size_bytes": document.size_bytes},
        )
    )
    reader.read(document, trace_id)
    return document


@router.get("/{document_id}")
def get_document(document_id: UUID, user: User, repos: Repos) -> Document:
    document = repos.documents.get(document_id, owner_id=user.id)
    if document is None:
        raise not_found("Document")
    return document


def _clean_filename(raw: str) -> str:
    """Keep only the name: no folders and no control characters."""
    name = PurePosixPath(raw.replace("\\", "/")).name
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if not name or len(name) > 255:
        raise ApiError(422, "FILE_NAME_INVALID", "The file needs a name of 1 to 255 characters")
    return name


def _detect_type(filename: str, content: bytes) -> ContentType:
    """Check the extension AND the content. The browser's own claim is not trusted."""
    content_type = TYPES_BY_EXTENSION.get(PurePosixPath(filename.lower()).suffix)
    looks_like_pdf = content.startswith(b"%PDF-")
    looks_like_text = b"\x00" not in content and not looks_like_pdf

    if content_type == ContentType.PDF and looks_like_pdf:
        return content_type
    if content_type in (ContentType.CSV, ContentType.TXT) and looks_like_text:
        return content_type
    raise ApiError(415, "FILE_TYPE_NOT_ALLOWED", "Only real CSV, PDF and TXT files are allowed")
