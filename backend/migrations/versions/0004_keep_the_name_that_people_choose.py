"""keep the name that people choose"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def replace_save_user(*names: str) -> None:
    """The same function as in 0003. The first of `names` that is filled in becomes the name."""
    name = ", ".join(f"nullif(user_metadata->>'{key}', '')" for key in names)
    op.execute(  # The names are fixed words from this file, never something a person typed.
        f"""
        CREATE OR REPLACE FUNCTION app.save_user(
            user_id uuid, user_email text, app_metadata jsonb, user_metadata jsonb,
            joined_at timestamptz, login_at timestamptz
        ) RETURNS void LANGUAGE sql SET search_path = '' AS $$
            INSERT INTO app.users AS saved
                (id, email, name, login_methods, role, created_at, last_login_at)
            VALUES (
                user_id,
                user_email,
                coalesce({name}),
                ARRAY(SELECT jsonb_array_elements_text(coalesce(app_metadata->'providers', '[]'))),
                CASE WHEN app_metadata->>'role' IN ('auditor', 'admin')
                    THEN app_metadata->>'role' ELSE 'user' END,
                coalesce(joined_at, now()),
                login_at
            )
            ON CONFLICT (id) DO UPDATE SET
                email = excluded.email,
                name = excluded.name,
                login_methods = excluded.login_methods,
                role = excluded.role,
                last_login_at = excluded.last_login_at
        $$
    """  # noqa: S608
    )


def upgrade() -> None:
    # Google and GitHub write full_name again at every login, so the profile page uses its own key.
    replace_save_user("display_name", "full_name", "user_name")


def downgrade() -> None:
    replace_save_user("full_name", "user_name")
