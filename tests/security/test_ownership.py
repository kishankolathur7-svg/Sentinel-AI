"""One user must never see, use or discover another user's data."""

from uuid import uuid4

import pytest


def same_error(first, second):
    """Identical apart from the trace id."""
    a, b = first.json()["error"], second.json()["error"]
    return first.status_code == second.status_code and a | {"trace_id": ""} == b | {"trace_id": ""}


@pytest.mark.parametrize("other", ["bob", "auditor", "admin"])
def test_other_users_get_404(client, login, alice, upload, create_task, assert_error, other):
    document_id = upload(alice).json()["id"]
    task_id = create_task(alice).json()["id"]
    other = login(other)

    document = client.get(f"documents/{document_id}", headers=other)
    task = client.get(f"tasks/{task_id}", headers=other)
    assert_error(document, 404, "NOT_FOUND")
    assert_error(task, 404, "NOT_FOUND")

    # "Not yours" must look exactly like "does not exist".
    assert same_error(document, client.get(f"documents/{uuid4()}", headers=other))
    assert same_error(task, client.get(f"tasks/{uuid4()}", headers=other))


def test_task_list_shows_only_your_own(client, alice, bob, create_task):
    create_task(alice)
    assert client.get("tasks", headers=bob).json() == {"items": [], "next_cursor": None}


def test_cannot_use_another_users_document(alice, bob, upload, create_task, assert_error):
    document_id = upload(alice).json()["id"]
    assert_error(create_task(bob, document_id=document_id), 404, "NOT_FOUND")


def test_cannot_choose_the_owner(alice, create_task, assert_error):
    assert_error(create_task(alice, owner_id=str(uuid4())), 422, "VALIDATION_ERROR")


def test_same_idempotency_key_is_separate_for_each_user(alice, bob, create_task):
    first, second = create_task(alice, key="same"), create_task(bob, key="same")
    assert first.status_code == second.status_code == 202
    assert first.json()["id"] != second.json()["id"]
