"""fill users from supabase logins"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def has_supabase_logins() -> bool:
    """The database that Docker starts has no `auth.users`. There, `app.users` stays empty."""
    return op.get_bind().scalar(sa.text("SELECT to_regclass('auth.users') IS NOT NULL"))


def upgrade() -> None:
    op.add_column("users", sa.Column("email", sa.Text(), nullable=True), schema="app")
    op.add_column("users", sa.Column("name", sa.Text(), nullable=True), schema="app")
    op.add_column(
        "users",
        sa.Column(
            "login_methods", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False
        ),
        schema="app",
    )
    op.add_column(
        "users", sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True), schema="app"
    )

    # People can edit user_metadata themselves, so only app_metadata may decide the role.
    op.execute("""
        CREATE FUNCTION app.save_user(
            user_id uuid, user_email text, app_metadata jsonb, user_metadata jsonb,
            joined_at timestamptz, login_at timestamptz
        ) RETURNS void LANGUAGE sql SET search_path = '' AS $$
            INSERT INTO app.users AS saved
                (id, email, name, login_methods, role, created_at, last_login_at)
            VALUES (
                user_id,
                user_email,
                coalesce(
                    nullif(user_metadata->>'full_name', ''), nullif(user_metadata->>'user_name', '')
                ),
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
    """)
    # SECURITY DEFINER: Supabase's login service may not write to our tables itself.
    # A problem here only gives a warning, because it must never stop someone from logging in.
    op.execute("""
        CREATE FUNCTION app.copy_login() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                DELETE FROM app.users WHERE id = OLD.id;
            ELSE
                PERFORM app.save_user(
                    NEW.id, NEW.email, NEW.raw_app_meta_data, NEW.raw_user_meta_data,
                    NEW.created_at, NEW.last_sign_in_at
                );
            END IF;
            RETURN NULL;
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING 'app.users was not updated: %', SQLERRM;
            RETURN NULL;
        END
        $$
    """)
    if has_supabase_logins():
        op.execute("""
            CREATE TRIGGER copy_login_to_app_users
            AFTER INSERT OR UPDATE OR DELETE ON auth.users
            FOR EACH ROW EXECUTE FUNCTION app.copy_login()
        """)
        op.execute("""
            SELECT app.save_user(
                id, email, raw_app_meta_data, raw_user_meta_data, created_at, last_sign_in_at
            ) FROM auth.users
        """)


def downgrade() -> None:
    if has_supabase_logins():
        op.execute("DROP TRIGGER IF EXISTS copy_login_to_app_users ON auth.users")
    op.execute("DROP FUNCTION app.copy_login()")
    op.execute("DROP FUNCTION app.save_user(uuid, text, jsonb, jsonb, timestamptz, timestamptz)")
    op.drop_column("users", "last_login_at", schema="app")
    op.drop_column("users", "login_methods", schema="app")
    op.drop_column("users", "name", schema="app")
    op.drop_column("users", "email", schema="app")
