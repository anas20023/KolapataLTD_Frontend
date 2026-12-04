"""Add slo_configs and verification_results tables.

Revision ID: 0004_slo_verification
Revises: 0003_p5_sim_agent
Create Date: 2026-12-05
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0004_slo_verification"
down_revision = "0003_p5_sim_agent"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "slo_configs" not in existing_tables:
        op.create_table(
            "slo_configs",
            sa.Column("service_id", sa.String(64), primary_key=True),
            sa.Column("objective", sa.Float, nullable=False, server_default="0.999"),
            sa.Column("version", sa.Integer, nullable=False, server_default="1"),
            sa.Column("updated_by", sa.String(128), nullable=False, server_default="system"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "verification_results" not in existing_tables:
        op.create_table(
            "verification_results",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("recovered", sa.Boolean, nullable=False),
            sa.Column("cause_removed", sa.Boolean, nullable=False),
            sa.Column("symptom_resolved", sa.Boolean, nullable=False),
            sa.Column("hold_satisfied", sa.Boolean, nullable=False),
            sa.Column("metastable_retry_storm", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("proposed_next_step", sa.Text, nullable=False, server_default=""),
            sa.Column("summary", sa.Text, nullable=False),
            sa.Column("verified_by", sa.String(128), nullable=False, server_default="verifier"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )


def downgrade() -> None:
    op.drop_table("verification_results")
    op.drop_table("slo_configs")
