"""Process-local ordering for newly created audit events."""

from datetime import datetime, timedelta
from threading import Lock

from app.schemas.common import utc_now

_lock = Lock()
_last_timestamp: datetime | None = None


def next_audit_timestamp() -> datetime:
    """Allocate a strictly increasing UTC timestamp within this process."""
    global _last_timestamp

    with _lock:
        current = utc_now()

        if _last_timestamp is not None and current <= _last_timestamp:
            current = _last_timestamp + timedelta(microseconds=1)

        _last_timestamp = current
        return current
