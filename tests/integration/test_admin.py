"""The admin dashboard: who has an account and which role, and is everything set up?"""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import insert, select, update

from app.database.tables import admins, auditors, users

START = datetime(2026, 1, 25, 9, 0, tzinfo=UTC)
WEEK = {"from": START.isoformat()}


@pytest.fixture
def admin(login):
    return login("admin")


@pytest.fixture
def overview(client, admin):
    def _overview(start=START):
        response = client.get("admin/overview", headers=admin, params={"from": start.isoformat()})
        assert response.status_code == 200, response.text
        return response.json()

    return _overview


@pytest.fixture
def set_role(client, admin):
    def _set(email, role, headers=admin):
        return client.post("admin/roles", headers=headers, json={"email": email, "role": role})

    return _set


@pytest.fixture
def role_events(app):
    def _events():
        filters = dict.fromkeys(["task_id", "search", "created_from", "created_to", "after"])
        return app.state.repositories.audit.list(event_type="role.changed", limit=10, **filters)

    return _events


def test_only_admins_may_use_it(client, login, assert_error, set_role, overview):
    for path in ("admin/overview", "admin/people"):
        assert client.get(path, headers=login("admin"), params=WEEK).status_code == 200
        assert_error(client.get(path, params=WEEK), 401, "AUTH_TOKEN_MISSING")
        for username in ("alice", "auditor"):
            answer = client.get(path, headers=login(username), params=WEEK)
            assert_error(answer, 403, "FORBIDDEN")
    for username in ("alice", "auditor"):
        assert_error(set_role("a@example.com", "admin", login(username)), 403, "FORBIDDEN")
    assert overview()["waiting"] == []


def test_an_empty_system(client, admin, settings, overview):
    assert overview() == {
        "people": 0,
        "logged_in_today": 0,
        "latest_logins": [],
        "tasks_per_day": [0] * 7,
        "documents": {},
        "waiting": [],
        "system": {
            "storage": "postgres" if settings.database_url else "memory",
            "ai_model": None,
            "dev_login_enabled": True,
        },
    }
    people = client.get("admin/people", headers=admin, params=WEEK).json()
    assert people == {"items": [], "next_cursor": None}


def test_counts_the_work_of_everyone_without_showing_it(
    client, admin, alice, bob, upload, create_task, finished
):
    upload(alice, name="salary-secret.csv")
    finished(alice, create_task(alice, request="What is my salary?"))
    finished(bob, create_task(bob))
    six_days_ago = datetime.now(UTC) - timedelta(days=6, hours=1)

    params = {"from": six_days_ago.isoformat()}
    response = client.get("admin/overview", headers=admin, params=params)
    assert response.json()["tasks_per_day"] == [0, 0, 0, 0, 0, 0, 2]
    assert response.json()["documents"] == {"READY": 1}
    assert "salary" not in response.text


def test_every_task_belongs_to_the_right_day(alice, create_task, overview):
    created_at = datetime.fromisoformat(create_task(alice).json()["created_at"])
    day = timedelta(days=1)
    assert overview(created_at)["tasks_per_day"] == [1, 0, 0, 0, 0, 0, 0]
    assert overview(created_at - day)["tasks_per_day"] == [0, 1, 0, 0, 0, 0, 0]
    assert sum(overview(created_at - 7 * day)["tasks_per_day"]) == 0
    assert sum(overview(created_at + timedelta(microseconds=1))["tasks_per_day"]) == 0


def test_an_email_gets_a_role_before_it_has_an_account(set_role, overview, role_events):
    assert set_role(" New@Example.com ", "auditor").status_code == 204
    waiting = {"email": "new@example.com", "role": "auditor", "has_account": False}
    assert overview()["waiting"] == [waiting]

    assert set_role("new@example.com", "admin").status_code == 204
    assert overview()["waiting"] == [waiting | {"role": "admin"}]
    assert set_role("new@example.com", "admin").status_code == 204  # changes nothing
    assert set_role("new@example.com", "user").status_code == 204
    assert overview()["waiting"] == []

    events = role_events()
    assert [(event.details["old_role"], event.details["new_role"]) for event in events] == [
        ("admin", "user"),
        ("auditor", "admin"),
        ("user", "auditor"),
    ]
    assert all(event.actor_id and event.details["user_id"] is None for event in events)
    assert "example.com" not in str(events)  # auditors can never delete an event


@pytest.mark.parametrize("email", ["", "priya", "a@b", "two words@example.com", "a@b@example.com"])
def test_something_that_is_not_an_email_is_refused(set_role, assert_error, email):
    assert_error(set_role(email, "admin"), 422, "VALIDATION_ERROR")


def test_an_unknown_role_is_refused(set_role, assert_error):
    assert_error(set_role("a@example.com", "boss"), 422, "VALIDATION_ERROR")


@pytest.mark.parametrize("database_url", ["postgres"], indirect=True)
class TestAccounts:
    @pytest.fixture
    def people(self, app):
        """Three accounts, the last one is the newest."""
        rows = [
            {"email": "Priya@example.com", "name": "Priya", "role": "admin"},
            {"email": "sam@example.com", "name": None, "role": "user"},
            {"email": None, "name": None, "role": "user"},
        ]
        for day, row in enumerate(rows):
            row |= {"id": uuid4(), "created_at": START + timedelta(days=day)}
            row |= {"login_methods": ["google"], "last_login_at": None}
        with app.state.engine.begin() as db:
            db.execute(insert(users), rows)
        return rows

    @pytest.fixture
    def admin_with_account(self, app, people, client, admin):
        """The test login "admin", now with an account."""
        client.post(
            "tasks", headers=admin | {"Idempotency-Key": "k"}, json={"request": "Add it up"}
        )
        with app.state.engine.begin() as db:
            db.execute(insert(admins), [{"email": "priya@example.com"}])
            my_id = UUID(client.get("tasks", headers=admin).json()["items"][0]["owner_id"])
            db.execute(update(users).where(users.c.id == people[0]["id"]).values(id=my_id))
        return my_id

    def test_lists_everyone_newest_first(self, client, admin, people, overview):
        assert overview()["people"] == 3
        params = WEEK | {"limit": 2}
        first = client.get("admin/people", headers=admin, params=params).json()
        assert [person["email"] for person in first["items"]] == [None, "sam@example.com"]
        params["cursor"] = first["next_cursor"]
        assert client.get("admin/people", headers=admin, params=params).json() == {
            "items": [
                {
                    "id": str(people[0]["id"]),
                    "email": "Priya@example.com",
                    "name": "Priya",
                    "role": "admin",
                    "is_you": False,
                    "last_login_at": None,
                    "tasks": 0,
                }
            ],
            "next_cursor": None,
        }

    def test_shows_the_latest_logins(self, app, people, overview):
        """`from` is the start of the day 6 days ago, so today starts 6 days later."""
        today = START + timedelta(days=6)
        logins = [today + timedelta(hours=2), today - timedelta(seconds=1), None]
        with app.state.engine.begin() as db:
            for person, moment in zip(people, logins, strict=True):
                change = update(users).where(users.c.id == person["id"])
                db.execute(change.values(last_login_at=moment))
        found = overview()
        assert found["logged_in_today"] == 1
        assert found["latest_logins"] == [
            {"id": str(people[0]["id"]), "name": "Priya", "last_login_at": "2026-01-31T11:00:00Z"},
            {
                "id": str(people[1]["id"]),
                "name": "sam@example.com",
                "last_login_at": "2026-01-31T08:59:59Z",
            },
        ]

    def test_shows_who_you_are_and_counts_tasks_since_the_start(
        self, client, admin, admin_with_account
    ):
        def me(start):
            params = {"from": start.isoformat()}
            items = client.get("admin/people", headers=admin, params=params).json()["items"]
            return next(person for person in items if person["is_you"])

        assert me(START)["id"] == str(admin_with_account)
        assert me(START)["tasks"] == 1
        assert me(datetime.now(UTC) + timedelta(minutes=1))["tasks"] == 0

    def test_an_email_that_is_not_confirmed_waits_too(self, app, people, overview, set_role):
        with app.state.engine.begin() as db:
            db.execute(insert(admins), [{"email": "priya@example.com"}])
        # The database keeps the role "user" until the email is confirmed.
        set_role("SAM@example.com", "auditor")
        assert overview()["waiting"] == [
            {"email": "sam@example.com", "role": "auditor", "has_account": True}
        ]

    def test_an_email_is_never_in_both_tables(self, app, set_role):
        with app.state.engine.begin() as db:
            for table in (admins, auditors):
                db.execute(insert(table), [{"email": "both@example.com"}])
        set_role("both@example.com", "auditor")
        with app.state.engine.connect() as db:
            assert list(db.scalars(select(admins.c.email))) == []
            assert list(db.scalars(select(auditors.c.email))) == ["both@example.com"]

    def test_the_audit_log_says_whose_role_changed(self, people, set_role, role_events):
        set_role("sam@example.com", "auditor")
        assert role_events()[0].details["user_id"] == str(people[1]["id"])

    def test_nobody_changes_their_own_role(
        self, admin_with_account, set_role, assert_error, role_events
    ):
        """So there is always at least one admin left."""
        assert_error(set_role("PRIYA@example.com", "user"), 409, "OWN_ROLE")
        assert role_events() == []

    def test_an_old_login_of_a_former_admin_has_no_power(
        self, app, admin_with_account, set_role, assert_error, overview
    ):
        """A login token keeps its role for up to an hour."""
        with app.state.engine.begin() as db:
            mine = users.c.id == admin_with_account
            db.execute(update(users).where(mine).values(role="user"))
        assert_error(set_role("friend@example.com", "admin"), 403, "FORBIDDEN")
        assert [person["email"] for person in overview()["waiting"]] == ["priya@example.com"]

    def test_without_test_logins_the_admin_needs_an_account(
        self, settings, app, set_role, assert_error
    ):
        app.state.settings = settings.model_copy(update={"dev_auth_enabled": False})
        assert_error(set_role("friend@example.com", "admin"), 403, "FORBIDDEN")
