from datetime import datetime
from uuid import UUID

import pytest


def test_create_and_read_a_task(client, alice, upload, create_task):
    document_id = upload(alice).json()["id"]
    response = create_task(alice, document_id=document_id, request="  Find the total  ")

    assert response.status_code == 202

    task = response.json()

    assert task["request"] == "Find the total"
    assert task["document_id"] == document_id
    assert task["status"] == "QUEUED"
    assert task["is_mock"] is True
    assert task["result"] is None
    assert task["created_at"].endswith("Z")
    assert client.get(f"tasks/{task['id']}", headers=alice).json() == task


def test_retry_with_the_same_key_returns_the_first_task(app, client, alice, create_task):
    first, again = create_task(alice), create_task(alice)

    assert again.status_code == 202
    assert again.json() == first.json()
    assert len(client.get("tasks", headers=alice).json()["items"]) == 1

    # Retrying must not create duplicate audit events.
    events = app.state.repositories.audit.list_for_task(UUID(first.json()["id"]))

    assert len(events) == 2

    assert sorted(event.event_type for event in events) == [
        "safety.input_passed",
        "task.created",
    ]


def test_same_key_with_different_data_is_a_conflict(alice, create_task, assert_error):
    create_task(alice, request="first")

    assert_error(
        create_task(alice, request="second"),
        409,
        "IDEMPOTENCY_CONFLICT",
    )


def test_idempotency_key_is_required(client, alice, assert_error):
    response = client.post(
        "tasks",
        headers=alice,
        json={"request": "hello"},
    )

    error = assert_error(response, 422, "VALIDATION_ERROR")

    assert "idempotency-key" in error["message"].lower()


@pytest.mark.parametrize(
    "body",
    [
        {"request": " "},
        {"request": "x" * 4001},
        {"request": "a\0b"},
        {"document_id": "x"},
    ],
)
def test_invalid_task(alice, create_task, assert_error, body):
    assert_error(
        create_task(alice, **body),
        422,
        "VALIDATION_ERROR",
    )


def test_pages_show_every_task_once_newest_first(client, alice, create_task):
    created = []

    for i in range(5):
        response = create_task(alice, key=str(i))

        assert response.status_code == 202

        created.append(response.json())

    # Match the repository's documented ordering contract.
    # UUID provides a deterministic tie-breaker for equal timestamps.
    expected = sorted(
        created,
        key=lambda task: (
            datetime.fromisoformat(task["created_at"]),
            UUID(task["id"]),
        ),
        reverse=True,
    )

    expected_ids = [task["id"] for task in expected]

    seen = []
    cursor = None
    pages = 0

    while pages == 0 or cursor:
        assert pages < 3, "Pagination returned too many pages"

        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})

        response = client.get(
            "tasks",
            headers=alice,
            params=params,
        )

        assert response.status_code == 200

        page = response.json()

        assert len(page["items"]) <= 2

        seen.extend(task["id"] for task in page["items"])

        cursor = page["next_cursor"]
        pages += 1

    assert pages == 3
    assert len(seen) == 5
    assert len(set(seen)) == 5
    assert seen == expected_ids
    assert cursor is None


def test_filter_by_status(client, alice, create_task):
    create_task(alice)

    def count(status):
        response = client.get(
            "tasks",
            headers=alice,
            params={"status": status},
        )

        assert response.status_code == 200

        return len(response.json()["items"])

    assert count("QUEUED") == 1
    assert count("FAILED") == 0


@pytest.mark.parametrize(
    "params",
    [
        {"status": "DONE"},
        {"limit": 0},
        {"limit": 101},
    ],
)
def test_invalid_list_options(client, alice, assert_error, params):
    assert_error(
        client.get("tasks", headers=alice, params=params),
        422,
        "VALIDATION_ERROR",
    )


@pytest.mark.parametrize(
    "cursor",
    ["abc", "\u00e9", "MjAyNi0wMS0wMXxub3BlCg=="],
)
def test_invalid_cursor(client, alice, assert_error, cursor):
    response = client.get(
        "tasks",
        headers=alice,
        params={"cursor": cursor},
    )

    assert_error(response, 400, "CURSOR_INVALID")
