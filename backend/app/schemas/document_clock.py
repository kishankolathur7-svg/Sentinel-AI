"""Process-local document creation timestamp ordering."""

from datetime import datetime, timedelta
from threading import Lock

from app.schemas.common import utc_now

_lock = Lock()
_last_timestamp: datetime | None = None


def next_document_timestamp() -> datetime:
    """Return a strictly increasing document creation timestamp."""
    global _last_timestamp

    with _lock:
        current = utc_now()

        if _last_timestamp is not None and current <= _last_timestamp:
            current = _last_timestamp + timedelta(microseconds=1)

        _last_timestamp = current
        return current
