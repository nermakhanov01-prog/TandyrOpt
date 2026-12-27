"""Stage 9: notifications table for debt reminders and operational alerts

Revision ID: 0008_stage9_notifications
Revises: 0007_stage8_financial_ledger
Create Date: 2026-12-28 03:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0008_stage9_notifications"
down_revision = "0007_stage8_financial_ledger"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("customer_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("channel", sa.String(24), nullable=False),
        sa.Column("notification_type", sa.String(48), nullable=False),
        sa.Column("locale", sa.String(5), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("whatsapp_url", sa.Text(), nullable=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_notifications_tenant_customer",
            ondelete="CASCADE",
        ),
        sa.CheckConstraint(
            "channel IN ('WHATSAPP_LINK', 'IN_APP', 'EMAIL')",
            name="ck_notifications_notifications_valid_channel",
        ),
        sa.CheckConstraint(
            "status IN ('PENDING', 'SENT', 'DISMISSED')",
            name="ck_notifications_notifications_valid_status",
        ),
    )
    op.create_index("ix_notifications_tenant_created", "notifications", ["tenant_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_notifications_tenant_created", table_name="notifications")
    op.drop_table("notifications")
