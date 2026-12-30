"""The audit timeline of one task, and the CSV export."""

import csv
import io
from uuid import uuid4

import pytest

from app.api import audit
from app.api.dependencies import new_audit_event


@pytest.fixture
def auditor(login):
    return login("auditor")


@pytest.fixture
def add_event(app):
    def _add(event_type="task.created", details=None, task_id=None):
        event = new_audit_event(
            event_type, actor_id=uuid4(), trace_id="t", details=details or {}, task_id=task_id
        )
        app.state.repositories.audit.add(event)
        return str(event.id)

    return _add


@pytest.fixture
def export(client, auditor):
    def _export(**params):
        response = client.get("audit/export", headers=auditor, params=params)
        assert response.status_code == 200, response.text
        return list(csv.DictReader(io.StringIO(response.text)))

    return _export


def test_the_timeline_shows_one_task_oldest_first(client, alice, create_task):
    task_id = create_task(alice).json()["id"]
    create_task(alice, key="key-2")

    events = client.get(f"tasks/{task_id}/audit", headers=alice).json()

    assert [event["event_type"] for event in events] == ["task.created", "safety.input_passed"]
    assert {event["task_id"] for event in events} == {task_id}


def test_nobody_sees_the_timeline_of_someone_else(client, alice, bob, create_task, assert_error):
    task_id = create_task(alice).json()["id"]

    assert_error(client.get(f"tasks/{task_id}/audit", headers=bob), 404, "NOT_FOUND")


def test_export_is_a_csv_file(client, auditor, add_event):
    add_event()
    response = client.get("audit/export", headers=auditor)

    assert response.headers["content-type"].startswith("text/csv")
    assert "audit-events.csv" in response.headers["content-disposition"]


def test_export_has_every_event_once_in_all_batches(add_event, export, monkeypatch):
    monkeypatch.setattr(audit, "EXPORT_BATCH", 2)
    created = [add_event() for _ in range(5)]

    assert [row["id"] for row in export()] == created[::-1]


def test_export_without_events_has_only_the_heading(client, auditor):
    response = client.get("audit/export", headers=auditor)

    assert response.text.strip().split(",") == audit.EXPORT_COLUMNS


def test_export_uses_the_same_filters(add_event, export):
    task_id = uuid4()
    add_event()
    wanted = add_event("policy.denied", task_id=task_id)

    assert [row["id"] for row in export(type="policy.denied")] == [wanted]
    assert [row["id"] for row in export(task_id=str(task_id))] == [wanted]


def test_a_formula_cannot_run_in_excel(add_event, export):
    add_event("=1+1", details={"note": "a, b"})

    row = export()[0]
    assert row["event_type"] == "'=1+1"
    assert row["details"] == '{"note": "a, b"}'


def test_normal_users_cannot_export(client, alice, assert_error):
    assert_error(client.get("audit/export", headers=alice), 403, "FORBIDDEN")
