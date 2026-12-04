"""Add autonomous_configs table for continuous simulation & monitoring state.

Revision ID: 0005_autonomous_config
Revises: 0004_slo_verification
Create Date: 2026-12-05
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0005_autonomous_config"
down_revision = "0004_slo_verification"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    if "autonomous_configs" not in set(insp.get_table_names()):
        op.create_table(
            "autonomous_configs",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.text("true")),
            sa.Column("mode", sa.String(32), nullable=False, server_default="sequential"),
            sa.Column("interval_seconds", sa.Float, nullable=False, server_default="60"),
            sa.Column("sequential_cursor", sa.Integer, nullable=False, server_default="0"),
            sa.Column("logical_clock_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("last_fault_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("cycle_count", sa.Integer, nullable=False, server_default="0"),
            sa.Column("last_summary", sa.Text, nullable=False, server_default="idle"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("autonomous_configs")
