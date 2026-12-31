from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from app.schemas import document_clock


@pytest.fixture
def fixed_clock(monkeypatch):
    now = datetime(2026, 12, 31, tzinfo=UTC)
    monkeypatch.setattr(document_clock, "_last_timestamp", None)
    monkeypatch.setattr(document_clock, "utc_now", lambda: now)
    return now


def test_equal_document_timestamps_are_ordered(fixed_clock):
    timestamps = [document_clock.next_document_timestamp() for _ in range(10)]

    assert timestamps == [fixed_clock + timedelta(microseconds=index) for index in range(10)]


def test_document_clock_handles_rollback(fixed_clock, monkeypatch):
    first = document_clock.next_document_timestamp()

    monkeypatch.setattr(
        document_clock,
        "utc_now",
        lambda: fixed_clock - timedelta(seconds=1),
    )

    second = document_clock.next_document_timestamp()

    assert second == first + timedelta(microseconds=1)


def test_concurrent_document_timestamps_are_unique(fixed_clock):
    with ThreadPoolExecutor(max_workers=8) as pool:
        timestamps = list(
            pool.map(
                lambda _: document_clock.next_document_timestamp(),
                range(100),
            )
        )

    assert len(set(timestamps)) == 100
    assert min(timestamps) == fixed_clock
    assert max(timestamps) == (fixed_clock + timedelta(microseconds=99))
