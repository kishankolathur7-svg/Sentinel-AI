"""Page cursors, shared by every list that is sorted newest first."""

import base64
import binascii
from datetime import datetime
from uuid import UUID

from app.core.errors import ApiError
from app.core.repositories import ListPosition


def encode_cursor(position: ListPosition) -> str:
    text = f"{position.created_at.isoformat()}|{position.id}"
    return base64.urlsafe_b64encode(text.encode()).decode()


def decode_cursor(cursor: str) -> ListPosition:
    try:
        created_at, item_id = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        position = ListPosition(datetime.fromisoformat(created_at), UUID(item_id))
        if position.created_at.tzinfo is None:
            raise ValueError("Cursor time has no timezone")
        return position
    except (ValueError, binascii.Error) as exc:
        raise ApiError(400, "CURSOR_INVALID", "This page link is not valid") from exc
