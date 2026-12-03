"""fallback chain tables

Revision ID: 20261203_0001
Revises:
Create Date: 2026-12-03
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op

from fallback_orchestrator.db import GUID

revision = "20261203_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_model_capability",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("org_id", GUID(), nullable=False),
        sa.Column("site_id", GUID(), nullable=False),
        sa.Column("model_id", sa.String(length=128), nullable=False),
        sa.Column("vendor", sa.String(length=64), nullable=False),
        sa.Column("context_window", sa.Integer(), nullable=False, server_default="8192"),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False, server_default="4096"),
        sa.Column("supports_streaming", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("supports_json_schema", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("supports_json_object", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("model_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("vendor_enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ai_model_capability_org_id", "ai_model_capability", ["org_id"])
    op.create_index("ix_ai_model_capability_site_id", "ai_model_capability", ["site_id"])
    op.create_index("ix_ai_model_capability_model_id", "ai_model_capability", ["model_id"])
    )
    op.create_table(
        "ai_model_route",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("org_id", GUID(), nullable=False),
        sa.Column("site_id", GUID(), nullable=False),
        sa.Column("route_key", sa.String(length=128), nullable=False),
        sa.Column("preferred_model_id", sa.String(length=128), nullable=False),
        sa.Column("fallback_model_ids", sa.Text(), nullable=False, server_default=""),
        sa.Column("allow_fallback", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ai_model_route_org_id", "ai_model_route", ["org_id"])
    op.create_index("ix_ai_model_route_site_id", "ai_model_route", ["site_id"])
    op.create_index("ix_ai_model_route_route_key", "ai_model_route", ["route_key"])
    )
    op.create_table(
        "ai_model_switch_log",
        sa.Column("id", GUID(), primary_key=True),
        sa.Column("org_id", GUID(), nullable=False),
        sa.Column("site_id", GUID(), nullable=False),
        sa.Column("request_id", sa.String(length=128), nullable=False),
        sa.Column("route_key", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("from_model", sa.String(length=128), nullable=False),
        sa.Column("to_model", sa.String(length=128), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_by", sa.String(length=64), nullable=False, server_default="system"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_ai_model_switch_log_org_id", "ai_model_switch_log", ["org_id"])
    op.create_index("ix_ai_model_switch_log_site_id", "ai_model_switch_log", ["site_id"])
    op.create_index("ix_ai_model_switch_log_request_id", "ai_model_switch_log", ["request_id"])
    )


def downgrade() -> None:
    op.drop_table("ai_model_switch_log")
    op.drop_table("ai_model_route")
    op.drop_table("ai_model_capability")
