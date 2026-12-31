"""The hash chain of the audit log, through the API and in the real database."""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from sqlalchemy import insert, text

from app.core.audit import new_audit_event
from app.database.tables import audit_events


def make_event(details=None):
    return new_audit_event("task.created", actor_id=uuid4(), trace_id="t", details=details or {})


@pytest.fixture
def audit(app):
    return app.state.repositories.audit


@pytest.fixture
def verify(client, login):
    headers = login("auditor")

    def _verify(**params):
        response = client.get("audit/verify", headers=headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    return _verify


@pytest.fixture
def tamper(postgres_url, app):
    """Do what a person with full access to the database can do: switch the protection off."""

    def _tamper(*statements):
        with app.state.engine.begin() as db:
            db.execute(text("ALTER TABLE app.audit_events DISABLE TRIGGER USER"))
            for statement in statements:
                db.execute(text(statement))
            db.execute(text("ALTER TABLE app.audit_events ENABLE TRIGGER USER"))

    return _tamper


only_postgres = pytest.mark.parametrize("database_url", ["postgres"], indirect=True)


def test_real_work_is_in_the_chain(client, alice, upload, create_task, verify):
    document_id = upload(alice).json()["id"]
    create_task(alice, document_id=document_id)
    client.app.state.task_runner.stop()  # wait until the task is finished
    client.app.state.document_reader.stop()

    result = verify()
    assert result["ok"] is True
    assert result["checked"] == result["last_sequence"] >= 4
    assert result["unprotected"] == 0
    assert result["problem"] is None


def test_an_empty_log_is_fine(verify):
    assert verify()["ok"] is True


# Numbers that PostgreSQL writes in another way than Python, and other unusual values.
@pytest.mark.parametrize(
    "value",
    [
        0.1,
        1.0,
        -0.0,
        1e23,
        1e-7,
        1.7976931348623157e308,
        10**30,
        True,
        None,
        "తెలుగు 🙂",
        [1, {"b": 2.0, "a": []}],
    ],
    ids=str,
)
def test_saving_does_not_change_the_hash(audit, verify, value):
    audit.add(make_event({"value": value, "a": 1}))

    assert verify()["ok"] is True


def test_the_known_hash(audit, verify):
    audit.add(make_event())
    known = verify()["last_hash"]
    audit.add(make_event())

    assert verify(known_hash=known)["ok"] is True
    assert verify(known_hash="0" * 64)["problem"]["kind"] == "known_hash_missing"


def test_events_saved_at_the_same_moment_make_one_chain(audit, verify):
    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(lambda _: audit.add(make_event()), range(200)))

    result = verify()
    assert (result["ok"], result["checked"]) == (True, 200)


@only_postgres
def test_an_event_of_a_cancelled_transaction_leaves_no_gap(app, audit, verify):
    event = make_event()
    audit.add(event)
    with pytest.raises(Exception, match="duplicate key"):
        audit.add(event)  # the same id twice cannot be saved
    audit.add(make_event())

    result = verify()
    assert (result["ok"], result["checked"]) == (True, 2)


@only_postgres
@pytest.mark.parametrize(
    ("statements", "kind", "sequence"),
    [
        (["UPDATE app.audit_events SET event_type = 'x' WHERE sequence = 3"], "event_changed", 3),
        (
            ["UPDATE app.audit_events SET details = '{\"a\": 1}' WHERE sequence = 3"],
            "event_changed",
            3,
        ),
        (["DELETE FROM app.audit_events WHERE sequence = 3"], "event_missing", 3),
        (["UPDATE app.audit_events SET sequence = NULL WHERE sequence = 3"], "event_missing", 3),
        (
            [
                "DELETE FROM app.audit_events WHERE sequence = 3",
                "UPDATE app.audit_events SET sequence = 3 WHERE sequence = 4",
                "UPDATE app.audit_events SET sequence = 4 WHERE sequence = 5",
            ],
            "event_changed",
            3,
        ),
    ],
    ids=["change type", "change details", "delete", "hide", "delete and renumber"],
)
def test_changes_in_the_database_are_noticed(audit, verify, tamper, statements, kind, sequence):
    for _ in range(5):
        audit.add(make_event())
    assert verify()["ok"] is True

    tamper(*statements)

    result = verify()
    assert result["ok"] is False
    assert (result["problem"]["kind"], result["problem"]["sequence"]) == (kind, sequence)


@only_postgres
def test_deleting_the_newest_events_needs_a_known_hash(audit, verify, tamper):
    for _ in range(5):
        audit.add(make_event())
    known = verify()["last_hash"]

    tamper("DELETE FROM app.audit_events WHERE sequence > 3")

    assert verify()["ok"] is True
    assert verify(known_hash=known)["problem"]["kind"] == "known_hash_missing"


@only_postgres
def test_events_from_before_the_chain_are_counted(app, audit, verify):
    with app.state.engine.begin() as db:
        db.execute(insert(audit_events), [make_event().model_dump()])
    audit.add(make_event())

    result = verify()
    assert (result["ok"], result["checked"], result["unprotected"]) == (True, 1, 1)


@only_postgres
def test_a_long_log_is_read_in_parts(audit, verify, monkeypatch):
    monkeypatch.setattr("app.data.postgres_repositories._CHAIN_BATCH", 2)
    for _ in range(5):
        audit.add(make_event())

    assert verify()["checked"] == 5


def test_normal_users_cannot_check_the_log(client, alice, assert_error):
    assert_error(client.get("audit/verify", headers=alice), 403, "FORBIDDEN")


def test_login_is_required(client, assert_error):
    assert_error(client.get("audit/verify"), 401, "AUTH_TOKEN_MISSING")


def test_an_invalid_known_hash_is_refused(client, login, assert_error):
    response = client.get("audit/verify", headers=login("auditor"), params={"known_hash": "abc"})
    assert_error(response, 422, "VALIDATION_ERROR")
