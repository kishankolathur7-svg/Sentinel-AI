import hashlib
import logging
import re
from pathlib import PurePosixPath
from typing import Annotated
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Response, UploadFile

from app.api.dependencies import Reader, Repos, TraceId
from app.api.middleware import file_too_large
from app.api.pagination import decode_cursor, encode_cursor
from app.auth.dependencies import User
from app.core.audit import new_audit_event
from app.core.errors import ApiError, not_found
from app.core.repositories import ListPosition
from app.schemas.document import ContentType, Document, DocumentPage, DocumentStatus
from app.schemas.document_clock import next_document_timestamp

logger = logging.getLogger("sentinel")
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
        status=DocumentStatus.UNREAD,
        error=None,
        created_at=next_document_timestamp(),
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


@router.get("")
def list_documents(
    user: User,
    repos: Repos,
    status: DocumentStatus | None = None,
    cursor: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> DocumentPage:
    """Your own files, newest first."""
    # Ask for one extra file to find out whether another page exists.
    found = repos.documents.list(
        user.id,
        status=status,
        after=decode_cursor(cursor) if cursor else None,
        limit=limit + 1,
    )
    items = found[:limit]
    next_cursor = None
    if len(found) > limit:
        next_cursor = encode_cursor(ListPosition(items[-1].created_at, items[-1].id))
    return DocumentPage(items=items, next_cursor=next_cursor)


@router.get("/{document_id}")
def get_document(document_id: UUID, user: User, repos: Repos) -> Document:
    document = repos.documents.get(document_id, owner_id=user.id)
    if document is None:
        raise not_found("Document")
    return document


@router.get("/{document_id}/file", response_class=Response)
def download_document(document_id: UUID, user: User, repos: Repos) -> Response:
    """The file itself, exactly as it was uploaded."""
    document = get_document(document_id, user, repos)
    try:
        content = repos.files.read(document.id)
    except FileNotFoundError as exc:
        raise ApiError(404, "FILE_MISSING", "This file is not on this server any more") from exc
    return Response(
        content,
        media_type=document.content_type,
        headers={
            # Always saved, never opened as a page of our own website.
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(document.filename, '')}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.post("/{document_id}/read", status_code=202)
def read_document_again(
    document_id: UUID, user: User, repos: Repos, reader: Reader, trace_id: TraceId
) -> Document:
    """Let the AI try a file again that it could not read. Does nothing if it is ready."""
    document = get_document(document_id, user, repos)
    if document.status == DocumentStatus.READY:
        return document
    if not repos.documents.set_status(document.id, DocumentStatus.UNREAD):
        raise not_found("Document")
    reader.read(document, trace_id)
    return document.model_copy(update={"status": DocumentStatus.UNREAD, "error": None})


@router.delete("/{document_id}", status_code=204)
def delete_document(document_id: UUID, user: User, repos: Repos, trace_id: TraceId) -> None:
    """Delete a file for good. Tasks that used it stay, with their answers."""
    event = new_audit_event(
        "document.deleted",
        actor_id=user.id,
        trace_id=trace_id,
        document_id=document_id,
        details={},
    )
    if not repos.documents.delete(document_id, owner_id=user.id, events=[event]):
        raise not_found("Document")
    try:
        repos.files.delete(document_id)
    except OSError:  # nobody can reach it any more, but someone has to clean it up
        logger.exception("A deleted file is still in the upload folder: %s", document_id)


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
