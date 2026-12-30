"""Supabase keeps logins in `auth.users`. The database copies them to our own `users` table."""

import json
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.auth.models import Role
from app.data.postgres_repositories import PostgresPeopleRepository
from app.database.engine import make_engine

GITHUB = {"provider": "github", "providers": ["github"]}


@pytest.fixture
def db(alembic_config, postgres_url):
    """A database that looks like Supabase, with two people from before our migrations."""
    engine = make_engine(postgres_url)
    command.downgrade(alembic_config, "0002")
    with engine.begin() as db:
        db.execute(text("CREATE SCHEMA auth"))
        db.execute(
            text("""
            CREATE TABLE auth.users (
                id uuid PRIMARY KEY, email text, raw_app_meta_data jsonb, raw_user_meta_data jsonb,
                created_at timestamptz DEFAULT now(), last_sign_in_at timestamptz,
                email_confirmed_at timestamptz DEFAULT now()
            )""")
        )
        sign_up(db, "early@example.com", GITHUB, {"user_name": "early-bird"})
        sign_up(db, "Boss@example.com", GITHUB | {"role": "admin"}, {})
    command.upgrade(alembic_config, "head")
    try:
        with engine.begin() as db:
            yield db
    finally:
        with engine.begin() as db:
            db.execute(text("DROP SCHEMA auth CASCADE"))
        engine.dispose()


def sign_up(db, email, app_metadata, user_metadata):
    user_id = uuid4()
    db.execute(
        text(
            "INSERT INTO auth.users (id, email, raw_app_meta_data, raw_user_meta_data)"
            " VALUES (:id, :email, :app, :own)"
        ),
        {
            "id": user_id,
            "email": email,
            "app": json.dumps(app_metadata),
            "own": json.dumps(user_metadata),
        },
    )
    return user_id


def saved(db, email):
    found = db.execute(text("SELECT * FROM app.users WHERE email = :email"), {"email": email})
    return found.mappings().one_or_none()


def login_role(db, email):
    """The role that Supabase puts in the login token."""
    return db.scalar(
        text("SELECT raw_app_meta_data->>'role' FROM auth.users WHERE email = :email"),
        {"email": email},
    )


def change(db, sql, email=None):
    db.execute(text(sql), {"email": email} if email else {})


def test_people_from_before_the_migration_are_copied(db):
    person = saved(db, "early@example.com")
    assert (person["name"], person["login_methods"]) == ("early-bird", ["github"])


def test_a_google_login_is_saved_and_kept_up_to_date(db):
    google = {"providers": ["google"]}
    user_id = sign_up(db, "priya@example.com", google, {"full_name": "Priya"})
    person = saved(db, "priya@example.com")
    assert (person["id"], person["name"], person["role"]) == (user_id, "Priya", "user")
    assert person["last_login_at"] is None

    db.execute(
        text(
            "UPDATE auth.users SET last_sign_in_at = now(), raw_app_meta_data = :app WHERE id = :id"
        ),
        {"id": user_id, "app": json.dumps({"providers": ["google", "github"]})},
    )
    person = saved(db, "priya@example.com")
    assert person["login_methods"] == ["google", "github"]
    assert person["last_login_at"] is not None


def test_a_chosen_name_wins_over_the_name_from_google(db):
    names = {"full_name": "Priya", "user_name": "priya-codes", "display_name": "Pri"}
    sign_up(db, "chosen@example.com", GITHUB, names)
    assert saved(db, "chosen@example.com")["name"] == "Pri"


def test_nobody_can_give_themselves_a_role(db):
    sign_up(db, "sly@example.com", GITHUB, {"role": "admin"})
    assert saved(db, "sly@example.com")["role"] == "user"


def test_a_deleted_account_is_removed(db):
    user_id = sign_up(db, "gone@example.com", GITHUB, {})
    db.execute(text("DELETE FROM auth.users WHERE id = :id"), {"id": user_id})
    assert saved(db, "gone@example.com") is None


def test_a_problem_in_our_table_never_stops_a_login(db):
    user_id = sign_up(db, "odd@example.com", {"providers": "not a list"}, {})
    assert saved(db, "odd@example.com") is None
    found = db.scalar(text("SELECT count(*) FROM auth.users WHERE id = :id"), {"id": user_id})
    assert found == 1


def test_people_who_already_had_a_role_keep_it(db):
    assert list(db.scalars(text("SELECT email FROM app.admins"))) == ["boss@example.com"]
    assert login_role(db, "Boss@example.com") == "admin"


@pytest.mark.parametrize(("table", "role"), [("admins", "admin"), ("auditors", "auditor")])
def test_an_email_in_a_table_gives_the_role_until_it_is_removed(db, table, role):
    sign_up(db, "Priya@example.com", GITHUB, {})
    add = f"INSERT INTO app.{table} (email) VALUES (:email)"  # noqa: S608
    change(db, add, "  PRIYA@example.com ")
    assert login_role(db, "Priya@example.com") == role
    assert saved(db, "Priya@example.com")["role"] == role
    # Supabase writes this column again at every login. The rest of it must stay.
    metadata = db.scalar(
        text("SELECT raw_app_meta_data FROM auth.users WHERE email = 'Priya@example.com'")
    )
    assert metadata == GITHUB | {"role": role}
    assert login_role(db, "early@example.com") is None

    remove = f"DELETE FROM app.{table} WHERE email = :email"  # noqa: S608
    change(db, remove, "priya@example.com")
    assert login_role(db, "Priya@example.com") == "user"
    assert saved(db, "Priya@example.com")["role"] == "user"


def test_an_email_can_be_added_before_the_person_has_an_account(db):
    change(db, "INSERT INTO app.auditors (email) VALUES (:email)", "new@example.com")
    sign_up(db, "new@example.com", GITHUB, {})
    assert login_role(db, "new@example.com") == "auditor"
    assert saved(db, "new@example.com")["role"] == "auditor"


def test_an_email_that_is_not_confirmed_gives_no_role(db):
    """Otherwise anyone could sign up with the address of an admin."""
    change(db, "INSERT INTO app.admins (email) VALUES (:email)", "new@example.com")
    change(
        db,
        "INSERT INTO auth.users (id, email, email_confirmed_at, raw_app_meta_data)"
        " VALUES (gen_random_uuid(), :email, NULL, '{}')",
        "new@example.com",
    )
    assert saved(db, "new@example.com")["role"] == "user"
    change(
        db,
        "UPDATE auth.users SET email_confirmed_at = now() WHERE email = :email",
        "new@example.com",
    )
    assert saved(db, "new@example.com")["role"] == "admin"


def test_admin_wins_when_an_email_is_in_both_tables(db):
    change(db, "INSERT INTO app.auditors (email) VALUES (:email)", "early@example.com")
    change(db, "INSERT INTO app.admins (email) VALUES (:email)", "early@example.com")
    assert login_role(db, "early@example.com") == "admin"
    change(db, "DELETE FROM app.admins WHERE email = :email", "early@example.com")
    assert login_role(db, "early@example.com") == "auditor"


def test_correcting_an_email_moves_the_role(db):
    sign_up(db, "right@example.com", GITHUB, {})
    change(db, "INSERT INTO app.admins (email) VALUES (:email)", "early@example.com")
    change(
        db,
        "UPDATE app.admins SET email = 'right@example.com' WHERE email = :email",
        "early@example.com",
    )
    assert login_role(db, "early@example.com") == "user"
    assert login_role(db, "right@example.com") == "admin"


def test_emptying_a_table_takes_every_role_away(db):
    change(db, "TRUNCATE app.admins")
    assert saved(db, "Boss@example.com")["role"] == "user"


def test_a_role_that_is_not_in_the_tables_is_taken_away(db):
    sign_up(db, "sly@example.com", GITHUB | {"role": "admin"}, {})
    assert login_role(db, "sly@example.com") == "user"


@pytest.mark.parametrize("email", ["", "priya", "@", "priya@"])
def test_something_that_is_not_an_email_is_refused(db, email):
    with pytest.raises(DBAPIError, match="is_an_email"), db.begin_nested():
        change(db, "INSERT INTO app.admins (email) VALUES (:email)", email or " ")


def test_an_admin_changes_a_role_on_the_website(db, postgres_url):
    """The same as writing in the table: the next login has the new role."""
    engine = make_engine(postgres_url)
    boss = saved(db, "Boss@example.com")["id"]
    people = PostgresPeopleRepository(engine)

    def set_role(role):
        people.set_role("early@example.com", role, actor_id=boss, trace_id="t", needs_account=True)
        return login_role(db, "early@example.com"), saved(db, "early@example.com")["role"]

    try:
        assert set_role(Role.AUDITOR) == ("auditor", "auditor")
        assert set_role(Role.ADMIN) == ("admin", "admin")
        assert people.waiting() == []
        assert set_role(Role.USER) == ("user", "user")
        assert login_role(db, "Boss@example.com") == "admin"
    finally:
        engine.dispose()
