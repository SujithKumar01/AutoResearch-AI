"""Identity, tenancy and audit tables.

Revision ID: 0001
Revises:
Create Date: 2026-11-07
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

S = "app"
APP_ROLE = "autoresearch_app"  # created by infra/compose/postgres/init.sh (DML only)
UUIDV7 = sa.text("uuidv7()")
NOW = sa.text("now()")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS citext")
    role = pg.ENUM("owner", "admin", "member", "viewer", name="workspace_role", schema=S)
    outcome = pg.ENUM("success", "denied", "error", name="audit_outcome", schema=S)

    op.create_table(
        "users",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=UUIDV7),
        sa.Column("email", pg.CITEXT(), nullable=False),
        sa.Column("password_hash", sa.Text()),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("email_verified_at", sa.DateTime(timezone=True)),
        sa.Column("failed_login_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("locked_until", sa.DateTime(timezone=True)),
        sa.Column("last_login_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.UniqueConstraint("email", name="uq_users_email"),
        schema=S,
    )
    op.create_table(
        "workspaces",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True, server_default=UUIDV7),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("slug", pg.CITEXT(), nullable=False),
        sa.Column(
            "created_by",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(f"{S}.users.id", name="fk_workspaces_created_by_users"),
            nullable=False,
        ),
        sa.Column("settings", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("slug", name="uq_workspaces_slug"),
        schema=S,
    )
    op.create_table(
        "workspace_members",
        sa.Column(
            "workspace_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(
                f"{S}.workspaces.id", ondelete="CASCADE", name="fk_workspace_members_workspace_id_workspaces"
            ),
            primary_key=True,
        ),
        sa.Column(
            "user_id",
            pg.UUID(as_uuid=True),
            sa.ForeignKey(f"{S}.users.id", ondelete="CASCADE", name="fk_workspace_members_user_id_users"),
            primary_key=True,
        ),
        sa.Column("role", role, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        schema=S,
    )
    op.create_index("ix_workspace_members_user_id", "workspace_members", ["user_id"], schema=S)
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=True), primary_key=True),
        sa.Column("workspace_id", pg.UUID(as_uuid=True)),
        sa.Column("actor_user_id", pg.UUID(as_uuid=True)),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("resource_type", sa.Text()),
        sa.Column("resource_id", pg.UUID(as_uuid=True)),
        sa.Column("outcome", outcome, nullable=False),
        sa.Column("request_id", sa.Text()),
        sa.Column("ip_hash", sa.LargeBinary()),
        sa.Column("user_agent", sa.Text()),
        sa.Column("metadata", pg.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=NOW),
        schema=S,
    )
    op.create_index(
        "ix_audit_logs_workspace_created", "audit_logs", ["workspace_id", sa.text("created_at DESC")], schema=S
    )

    # Audit log is append-only, enforced in the database for every role (not just by grants).
    op.execute(f"""
        CREATE FUNCTION {S}.forbid_change() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN RAISE EXCEPTION '% on %.% is not allowed (append-only)', TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME; END $$;
        CREATE TRIGGER audit_logs_append_only BEFORE UPDATE OR DELETE ON {S}.audit_logs
            FOR EACH ROW EXECUTE FUNCTION {S}.forbid_change();
    """)

    # Least-privilege grants for the application role (if it exists in this cluster).
    op.execute(f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT USAGE ON SCHEMA {S} TO {APP_ROLE};
            GRANT SELECT, INSERT, UPDATE, DELETE ON {S}.users, {S}.workspaces, {S}.workspace_members TO {APP_ROLE};
            GRANT SELECT, INSERT ON {S}.audit_logs TO {APP_ROLE};
            GRANT SELECT ON {S}.alembic_version TO {APP_ROLE};
          END IF;
        END $$;
    """)


def downgrade() -> None:
    op.execute(f"DROP TRIGGER IF EXISTS audit_logs_append_only ON {S}.audit_logs")
    op.execute(f"DROP FUNCTION IF EXISTS {S}.forbid_change()")
    op.drop_index("ix_audit_logs_workspace_created", table_name="audit_logs", schema=S)
    op.drop_table("audit_logs", schema=S)
    op.drop_index("ix_workspace_members_user_id", table_name="workspace_members", schema=S)
    op.drop_table("workspace_members", schema=S)
    op.drop_table("workspaces", schema=S)
    op.drop_table("users", schema=S)
    op.execute(f"DROP TYPE IF EXISTS {S}.audit_outcome")
    op.execute(f"DROP TYPE IF EXISTS {S}.workspace_role")
