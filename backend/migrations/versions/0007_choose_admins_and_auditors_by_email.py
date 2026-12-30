"""choose admins and auditors by email"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

ROLES = {"admins": "admin", "auditors": "auditor"}


def has_supabase_logins() -> bool:
    """The database that Docker starts has no `auth.users`. There, the tables have no effect."""
    return op.get_bind().scalar(sa.text("SELECT to_regclass('auth.users') IS NOT NULL"))


def upgrade() -> None:
    for table in ROLES:
        op.create_table(
            table,
            sa.Column("email", sa.Text(), nullable=False),
            sa.Column(
                "added_at",
                sa.DateTime(timezone=True),
                server_default=sa.text("now()"),
                nullable=False,
            ),
            sa.CheckConstraint("email LIKE '%_@_%'", name=f"ck_{table}_is_an_email"),
            sa.PrimaryKeyConstraint("email"),
            schema="app",
        )

    # People type these emails by hand, so capital letters and spaces around them do not matter.
    op.execute("""
        CREATE FUNCTION app.tidy_email() RETURNS trigger
        LANGUAGE plpgsql SET search_path = '' AS $$
        BEGIN
            NEW.email := lower(btrim(NEW.email));
            RETURN NEW;
        END
        $$
    """)
    # Supabase puts raw_app_meta_data into the login token, and our API reads the role from there.
    # Only a confirmed email counts: otherwise anyone could sign up with the address of an admin.
    # SECURITY DEFINER: Supabase's login service may not read our tables itself.
    # A problem here only gives a warning, because it must never stop someone from logging in.
    op.execute("""
        CREATE FUNCTION app.set_login_role() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
        DECLARE
            address text := lower(btrim(NEW.email));
            new_role text := 'user';
        BEGIN
            IF NEW.email_confirmed_at IS NOT NULL THEN
                IF EXISTS (SELECT FROM app.admins WHERE email = address) THEN
                    new_role := 'admin';
                ELSIF EXISTS (SELECT FROM app.auditors WHERE email = address) THEN
                    new_role := 'auditor';
                END IF;
            END IF;
            IF coalesce(NEW.raw_app_meta_data->>'role', 'user') <> new_role THEN
                NEW.raw_app_meta_data := coalesce(NEW.raw_app_meta_data, '{}')
                    || jsonb_build_object('role', new_role);
            END IF;
            RETURN NEW;
        EXCEPTION WHEN OTHERS THEN
            RAISE WARNING 'the role was not updated: %', SQLERRM;
            RETURN NEW;
        END
        $$
    """)
    # An update that changes nothing makes the function above look at everyone again.
    op.execute("""
        CREATE FUNCTION app.refresh_login_roles() RETURNS trigger
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = '' AS $$
        BEGIN
            IF to_regclass('auth.users') IS NOT NULL THEN
                UPDATE auth.users SET raw_app_meta_data = raw_app_meta_data;
            END IF;
            RETURN NULL;
        END
        $$
    """)

    if has_supabase_logins():
        for table, role in ROLES.items():  # Nobody loses the role they already have.
            op.execute(
                sa.text(
                    f"INSERT INTO app.{table} (email)"  # noqa: S608
                    " SELECT DISTINCT lower(btrim(email)) FROM auth.users"
                    " WHERE raw_app_meta_data->>'role' = :role AND email LIKE '%_@_%'"
                ).bindparams(role=role)
            )
        op.execute("""
            CREATE TRIGGER set_role_from_our_tables
            BEFORE INSERT OR UPDATE ON auth.users
            FOR EACH ROW EXECUTE FUNCTION app.set_login_role()
        """)
    for table in ROLES:
        op.execute(f"""
            CREATE TRIGGER tidy_email BEFORE INSERT OR UPDATE ON app.{table}
            FOR EACH ROW EXECUTE FUNCTION app.tidy_email()
        """)
        op.execute(f"""
            CREATE TRIGGER refresh_login_roles
            AFTER INSERT OR UPDATE OR DELETE OR TRUNCATE ON app.{table}
            FOR EACH STATEMENT EXECUTE FUNCTION app.refresh_login_roles()
        """)


def downgrade() -> None:
    if has_supabase_logins():
        op.execute("DROP TRIGGER IF EXISTS set_role_from_our_tables ON auth.users")
    for table in ROLES:
        op.drop_table(table, schema="app")
    op.execute("DROP FUNCTION app.refresh_login_roles()")
    op.execute("DROP FUNCTION app.set_login_role()")
    op.execute("DROP FUNCTION app.tidy_email()")
