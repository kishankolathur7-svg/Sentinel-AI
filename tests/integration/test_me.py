"""The notes in the menu: how many of your own tasks and files have each status."""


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
