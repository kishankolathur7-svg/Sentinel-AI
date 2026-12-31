"""Regression tests for audit timestamp ordering."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest

from app.core.audit import new_audit_event as core_event
from app.schemas import audit_clock
from app.schemas.audit import new_audit_event as schema_event

FIXED_TIME = datetime(2026, 1, 31, tzinfo=UTC)


@pytest.fixture
def frozen_clock(monkeypatch):
    monkeypatch.setattr(audit_clock, "_last_timestamp", None)
    monkeypatch.setattr(audit_clock, "utc_now", lambda: FIXED_TIME)


def test_equal_clock_values_are_ordered(frozen_clock):
    timestamps = [audit_clock.next_audit_timestamp() for _ in range(10)]

    assert timestamps == [FIXED_TIME + timedelta(microseconds=index) for index in range(10)]


def test_both_event_factories_share_ordering(frozen_clock):
    events = [
        factory(
            "task.created",
            actor_id=None,
            trace_id="test",
            details={},
        )
        for factory in (core_event, schema_event, core_event)
    ]

    assert events[0].created_at < events[1].created_at
    assert events[1].created_at < events[2].created_at
    assert len({event.id for event in events}) == 3


def test_concurrent_timestamps_are_unique(frozen_clock):
    with ThreadPoolExecutor(max_workers=8) as executor:
        timestamps = list(
            executor.map(
                lambda _: audit_clock.next_audit_timestamp(),
                range(100),
            )
        )

    assert len(set(timestamps)) == 100
    assert min(timestamps) == FIXED_TIME
    assert max(timestamps) == FIXED_TIME + timedelta(microseconds=99)


def test_clock_rollback_preserves_order(frozen_clock, monkeypatch):
    first = audit_clock.next_audit_timestamp()

    monkeypatch.setattr(
        audit_clock,
        "utc_now",
        lambda: FIXED_TIME - timedelta(seconds=1),
    )

    second = audit_clock.next_audit_timestamp()

    assert second == first + timedelta(microseconds=1)
