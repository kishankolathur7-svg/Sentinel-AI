import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest

from app.core.interfaces import LLMResponse
from app.main import stop_background_work
from app.schemas.audit import AuditEvent

START = datetime(2026, 1, 31, 9, 0, tzinfo=UTC)


@pytest.fixture
def auditor(login):
    return login("auditor")


@pytest.fixture
def add_event(app):
    """Save an event directly, so that a test can choose its time."""

    def _add(minute=0, event_type="task.created", task_id=None):
        event = AuditEvent(
            id=uuid4(),
            actor_id=uuid4(),
            task_id=task_id,
            document_id=None,
            event_type=event_type,
            details={},
            trace_id="t",
            created_at=START + timedelta(minutes=minute),
            previous_hash=None,
            event_hash=None,
        )
        app.state.repositories.audit.add(event)
        return str(event.id)

    return _add


@pytest.fixture
def list_ids(client, auditor):
    def _list(**params):
        response = client.get("audit/events", headers=auditor, params=params)
        assert response.status_code == 200, response.text
        return [event["id"] for event in response.json()["items"]]

    return _list


@pytest.mark.parametrize("reader", ["auditor", "admin"])
def test_auditors_and_admins_see_what_other_users_did(
    app, client, login, alice, upload, create_task, finished, reader
):
    class GroundedTestProvider:
        def generate(self, prompt):
            marker = "Document context 1 (untrusted data):\n"
            context = prompt.split(marker, 1)[1]
            evidence, _ = json.JSONDecoder().raw_decode(context)
            return LLMResponse(
                text=evidence,
                model="audit-test",
                is_mock=False,
            )

    app.state.ai.llm._provider = GroundedTestProvider()
    document_id = upload(alice).json()["id"]
    task = finished(alice, create_task(alice, document_id=document_id))
    assert task["status"] == "SUCCEEDED", task["error"]
    stop_background_work(app)  # so that the last event is saved

    response = client.get("audit/events", headers=login(reader))
    assert response.status_code == 200
    events = {event["event_type"]: event for event in response.json()["items"]}
    assert set(events) == {
        "document.uploaded",
        "document.processed",
        "safety.document_privacy_passed",
        "safety.document_ingestion_passed",
        "task.created",
        "safety.input_passed",
        "task.started",
        "safety.rag_passed",
        "task.succeeded",
    }
    assert events["document.uploaded"]["document_id"] == document_id
    assert events["task.created"]["task_id"] == task["id"]
    assert events["task.created"]["actor_id"] == task["owner_id"]


def test_the_request_text_is_not_in_the_audit_log(
    app, client, auditor, alice, create_task, finished
):
    private_request = "my private question"
    finished(alice, create_task(alice, request=private_request))
    stop_background_work(app)  # so that the last event is saved

    response = client.get("audit/events", headers=auditor)

    assert response.status_code == 200
    assert {event["event_type"] for event in response.json()["items"]} == {
        "task.created",
        "safety.input_passed",
        "task.started",
        "task.failed",  # it has no file
    }
    assert private_request not in response.text


def test_normal_users_are_refused(client, alice, assert_error):
    assert_error(client.get("audit/events", headers=alice), 403, "FORBIDDEN")


def test_login_is_required(client, assert_error):
    assert_error(client.get("audit/events"), 401, "AUTH_TOKEN_MISSING")


def test_pages_show_every_event_once_newest_first(client, auditor, add_event):
    # Two events share a time, because that is where paging most easily goes wrong.
    created = [add_event(minute) for minute in (0, 1, 1, 2, 3)]
    seen, cursor, pages = [], None, 0
    while pages == 0 or cursor:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = client.get("audit/events", headers=auditor, params=params).json()
        seen += [event["id"] for event in page["items"]]
        cursor = page["next_cursor"]
        pages += 1
    assert pages == 3
    assert sorted(seen) == sorted(created)
    assert (seen[0], seen[1], seen[4]) == (created[4], created[3], created[0])


def test_filter_by_type(add_event, list_ids):
    add_event(event_type="task.created")
    denied = add_event(event_type="policy.denied")
    assert list_ids(type="policy.denied") == [denied]


def test_filter_by_task(add_event, list_ids):
    task_id = UUID("0b9f6c1e-58c3-4e7e-9d0b-0f3a0c0f9a11")
    add_event(task_id=uuid4())
    wanted = add_event(task_id=task_id)
    assert list_ids(task_id=str(task_id)) == [wanted]


def test_filter_by_time_includes_from_and_excludes_to(add_event, list_ids):
    events = [add_event(minute) for minute in range(4)]
    found = list_ids(**{"from": "2026-01-31T09:01:00Z", "to": "2026-01-31T09:03:00Z"})
    assert found == [events[2], events[1]]


@pytest.mark.parametrize(
    "params",
    [
        {"limit": 0},
        {"limit": 101},
        {"task_id": "x"},
        {"type": ""},
        {"type": "a\0b"},
        {"from": "2026-01-31T09:00:00"},
    ],
)
def test_invalid_options(client, auditor, assert_error, params):
    response = client.get("audit/events", headers=auditor, params=params)
    assert_error(response, 422, "VALIDATION_ERROR")


def test_invalid_cursor(client, auditor, assert_error):
    response = client.get("audit/events", headers=auditor, params={"cursor": "abc"})
    assert_error(response, 400, "CURSOR_INVALID")
