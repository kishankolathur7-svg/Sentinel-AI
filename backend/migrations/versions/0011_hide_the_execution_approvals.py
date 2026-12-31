"""move the execution approvals out of the public schema

Migration 0008 made this table in `public`. Supabase can publish that schema through its own web
API, so somebody could read or even add approvals without our API.
"""

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE public.p4_execution_approvals SET SCHEMA app")


def downgrade() -> None:
    op.execute("ALTER TABLE app.p4_execution_approvals SET SCHEMA public")
