"""Supabase keeps logins in `auth.users`. The database copies them to our own `users` table."""

import json
from uuid import uuid4

import pytest
from alembic import command
from sqlalchemy import text

from app.database.engine import make_engine

GITHUB = {"provider": "github", "providers": ["github"]}


@pytest.fixture
def db(alembic_config, postgres_url):
    """A database that looks like Supabase, with one person from before our migration."""
    engine = make_engine(postgres_url)
    command.downgrade(alembic_config, "0002")
    with engine.begin() as db:
        db.execute(text("CREATE SCHEMA auth"))
        db.execute(
            text("""
            CREATE TABLE auth.users (
                id uuid PRIMARY KEY, email text, raw_app_meta_data jsonb, raw_user_meta_data jsonb,
                created_at timestamptz DEFAULT now(), last_sign_in_at timestamptz
            )""")
        )
        sign_up(db, "early@example.com", GITHUB, {"user_name": "early-bird"})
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
        {"id": user_id, "app": json.dumps({"providers": ["google", "github"], "role": "admin"})},
    )
    person = saved(db, "priya@example.com")
    assert (person["login_methods"], person["role"]) == (["google", "github"], "admin")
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
