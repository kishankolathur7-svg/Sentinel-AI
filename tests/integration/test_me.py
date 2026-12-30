"""The menu and the dashboard of a normal user: numbers about your own work."""

from datetime import UTC, datetime, timedelta


def test_counts_only_your_own_work(client, login, assert_error, app):
    alice, bob = login("alice"), login("bob")
    assert_error(client.get("me/counts"), 401, "AUTH_TOKEN_MISSING")
    assert client.get("me/counts", headers=alice).json() == {"tasks": {}, "documents": {}}

    file = {"file": ("notes.txt", b"The rent is 900 euros.", "text/plain")}
    assert client.post("documents", headers=alice, files=file).status_code == 201
    for key in ("one", "two"):
        response = client.post(
            "tasks",
            headers=alice | {"Idempotency-Key": key},
            json={"request": "How much is the rent?"},
        )
        assert response.status_code == 202, response.text

    counts = client.get("me/counts", headers=alice).json()
    assert sum(counts["tasks"].values()) == 2
    assert sum(counts["documents"].values()) == 1
    for role in (bob, login("admin")):
        assert client.get("me/counts", headers=role).json() == {"tasks": {}, "documents": {}}


def test_counts_only_your_own_tasks_of_each_day(client, alice, bob, assert_error, create_task):
    params = {"from": (datetime.now(UTC) - timedelta(days=6, hours=1)).isoformat()}
    assert_error(client.get("me/week", params=params), 401, "AUTH_TOKEN_MISSING")
    create_task(alice, key="1")
    create_task(alice, key="2")
    create_task(bob, key="3")
    week = client.get("me/week", headers=alice, params=params).json()
    assert week == {"tasks_per_day": [0, 0, 0, 0, 0, 0, 2]}
    assert_error(client.get("me/week", headers=alice), 422, "VALIDATION_ERROR")
