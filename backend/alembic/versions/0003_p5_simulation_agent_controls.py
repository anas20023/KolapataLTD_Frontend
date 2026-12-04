"""Add P5 simulation runs, platform_settings, agent_runs, agent_steps, saga_steps & corrections.

Revision ID: 0003_p5_simulation_agent_controls
Revises: 0002_worker_heartbeats
Create Date: 2026-12-05
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "0003_p5_sim_agent"
down_revision = "0002_worker_heartbeats"
branch_labels = None
depends_on = None


def _ensure_column(insp: sa.Inspector, table: str, column: sa.Column[sa.Any]) -> None:
    cols = {c["name"] for c in insp.get_columns(table)}
    if column.name not in cols:
        op.add_column(table, column)


def upgrade() -> None:
    bind = op.get_bind()
    insp = inspect(bind)
    existing_tables = set(insp.get_table_names())

    if "platform_settings" not in existing_tables:
        op.create_table(
            "platform_settings",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("autonomy_level", sa.String(16), nullable=False, server_default="L1"),
            sa.Column("kill_switch_engaged", sa.Boolean, nullable=False, server_default=sa.text("false")),
            sa.Column("updated_by", sa.String(128), nullable=False, server_default="system"),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "simulation_runs" not in existing_tables:
        op.create_table(
            "simulation_runs",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("seed_incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("scenario_ref", sa.String(32), nullable=False),
            sa.Column("sim_clock_utc", sa.DateTime(timezone=True), nullable=False),
            sa.Column("phase", sa.String(32), nullable=False, server_default="pre_action"),
            sa.Column("status", sa.String(32), nullable=False, server_default="ACTIVE"),
            sa.Column("adapter_mode", sa.String(32), nullable=False, server_default="fixture"),
            sa.Column("controller_state", sa.JSON, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "agent_runs" not in existing_tables:
        op.create_table(
            "agent_runs",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("run_id", sa.String(64), nullable=True, index=True),
            sa.Column("incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("adapter", sa.String(32), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("steps_used", sa.Integer, nullable=False, server_default="0"),
            sa.Column("max_steps", sa.Integer, nullable=False, server_default="12"),
            sa.Column("tool_calls_used", sa.Integer, nullable=False, server_default="0"),
            sa.Column("max_tool_calls", sa.Integer, nullable=False, server_default="30"),
            sa.Column("tokens_used", sa.Integer, nullable=False, server_default="0"),
            sa.Column("max_tokens", sa.Integer, nullable=False, server_default="60000"),
            sa.Column("termination_reason", sa.Text, nullable=True),
            sa.Column("injection_flags", sa.JSON, nullable=False),
            sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        )

    if "agent_steps" not in existing_tables:
        op.create_table(
            "agent_steps",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("agent_run_id", sa.String(64), nullable=False, index=True),
            sa.Column("step_number", sa.Integer, nullable=False),
            sa.Column("tool", sa.String(64), nullable=False),
            sa.Column("arguments", sa.JSON, nullable=False),
            sa.Column("result", sa.Text, nullable=False),
            sa.Column("evidence_ids", sa.JSON, nullable=False),
            sa.Column("rag_chunk_ids", sa.JSON, nullable=False),
            sa.Column("guardrail_decisions", sa.JSON, nullable=False),
            sa.Column("reasoning_summary", sa.Text, nullable=False),
            sa.Column("tokens", sa.Integer, nullable=False, server_default="0"),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "operator_corrections" not in existing_tables:
        op.create_table(
            "operator_corrections",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("run_id", sa.String(64), nullable=True),
            sa.Column("original_cause", sa.JSON, nullable=True),
            sa.Column("corrected_cause", sa.JSON, nullable=False),
            sa.Column("evidence_ids", sa.JSON, nullable=False),
            sa.Column("actor", sa.String(128), nullable=False),
            sa.Column("rationale", sa.Text, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    if "saga_steps" not in existing_tables:
        op.create_table(
            "saga_steps",
            sa.Column("id", sa.String(64), primary_key=True),
            sa.Column("incident_id", sa.String(64), nullable=False, index=True),
            sa.Column("plan_id", sa.String(64), nullable=False),
            sa.Column("step_order", sa.Integer, nullable=False),
            sa.Column("action", sa.String(64), nullable=False),
            sa.Column("status", sa.String(32), nullable=False),
            sa.Column("details", sa.JSON, nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )

    insp = inspect(bind)
    _ensure_column(insp, "incidents", sa.Column("version", sa.Integer, nullable=False, server_default="1"))
    _ensure_column(insp, "observations", sa.Column("run_id", sa.String(64), nullable=True))
    _ensure_column(insp, "observations", sa.Column("phase", sa.String(32), nullable=False, server_default="pre_action"))
    _ensure_column(insp, "config_revisions", sa.Column("run_id", sa.String(64), nullable=True))
    _ensure_column(insp, "config_revisions", sa.Column("source", sa.String(32), nullable=False, server_default="git"))
    _ensure_column(insp, "remediation_plans", sa.Column("version", sa.Integer, nullable=False, server_default="1"))
    _ensure_column(insp, "remediation_plans", sa.Column("action_digest", sa.String(64), nullable=True))


def downgrade() -> None:
    op.drop_column("remediation_plans", "action_digest")
    op.drop_column("remediation_plans", "version")
    op.drop_column("config_revisions", "source")
    op.drop_column("config_revisions", "run_id")
    op.drop_column("observations", "phase")
    op.drop_column("observations", "run_id")
    op.drop_column("incidents", "version")
    op.drop_table("saga_steps")
    op.drop_table("operator_corrections")
    op.drop_table("agent_steps")
    op.drop_table("agent_runs")
    op.drop_table("simulation_runs")
    op.drop_table("platform_settings")
