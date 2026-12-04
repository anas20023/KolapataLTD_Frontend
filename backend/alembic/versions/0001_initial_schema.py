"""Initial CHA-BAGAN OPS AI schema (aligned with PostgreSQL + Better Auth Prisma store).

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-04
"""
from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "incidents",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("severity", sa.String(32), nullable=False),
        sa.Column("severity_reason", sa.Text(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("attributed_cause", sa.JSON(), nullable=True),
        sa.Column("blast_radius", sa.JSON(), nullable=False),
        sa.Column("error_budget_consumed", sa.Float(), nullable=False, server_default="0"),
        sa.Column("error_budget_remaining", sa.Float(), nullable=False, server_default="1"),
    )
    op.create_table(
        "history_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("entity_id", sa.String(64), nullable=False, index=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("actor", sa.String(128), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("note", sa.Text(), nullable=False),
    )
    op.create_table(
        "idempotency_keys",
        sa.Column("key", sa.String(128), primary_key=True),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "observations",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("service", sa.String(64), nullable=False, index=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
    )
    op.create_table(
        "config_revisions",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("repository", sa.String(128), nullable=False),
        sa.Column("path", sa.String(256), nullable=False),
        sa.Column("object_kind", sa.String(64), nullable=False),
        sa.Column("object_name", sa.String(128), nullable=False, index=True),
        sa.Column("field_name", sa.String(256), nullable=False),
        sa.Column("previous_value", sa.String(256), nullable=False),
        sa.Column("current_value", sa.String(256), nullable=False),
        sa.Column("commit_sha", sa.String(64), nullable=False),
        sa.Column("author", sa.String(128), nullable=False),
        sa.Column("committed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("is_emergency", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "remediation_plans",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("incident_id", sa.String(64), nullable=False, index=True),
        sa.Column("actions", sa.JSON(), nullable=False),
        sa.Column("ladder_level", sa.String(64), nullable=False),
        sa.Column("idempotency_class", sa.String(32), nullable=False),
        sa.Column("reversibility", sa.String(64), nullable=False),
        sa.Column("blast_radius", sa.JSON(), nullable=False),
        sa.Column("requires_approval", sa.Boolean(), nullable=False),
        sa.Column("approval_state", sa.String(32), nullable=False),
        sa.Column("approved_by", sa.String(128), nullable=True),
        sa.Column("rationale", sa.Text(), nullable=True),
    )
    op.create_table(
        "outbox_events",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False, server_default="PENDING"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("outbox_events")
    op.drop_table("remediation_plans")
    op.drop_table("config_revisions")
    op.drop_table("observations")
    op.drop_table("idempotency_keys")
    op.drop_table("history_events")
    op.drop_table("incidents")
