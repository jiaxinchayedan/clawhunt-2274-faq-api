"""faq tables, pg_trgm index and audit log

Revision ID: 0001_faq
Revises:
Create Date: 2026-12-04
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001_faq"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")

    op.create_table(
        "faq_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("category_code", sa.String(length=32), nullable=False),
        sa.Column("question", sa.String(length=200), nullable=False),
        sa.Column("answer_html", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="published"),
        sa.CheckConstraint(
            "category_code IN ('benefits','facilities','events','resources','account')",
            name="ck_faq_items_category",
        ),
        sa.CheckConstraint("status IN ('draft','published')", name="ck_faq_items_status"),
    )
    op.create_index("ix_faq_items_category_status", "faq_items", ["category_code", "status"])
    op.create_index(
        "ix_faq_items_question_trgm",
        "faq_items",
        ["question"],
        postgresql_using="gin",
        postgresql_ops={"question": "gin_trgm_ops"},
    )
    op.create_index(
        "ix_faq_items_answer_trgm",
        "faq_items",
        ["answer_html"],
        postgresql_using="gin",
        postgresql_ops={"answer_html": "gin_trgm_ops"},
    )

    op.create_table(
        "faq_view_daily",
        sa.Column(
            "faq_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("faq_items.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("view_date", sa.Date(), primary_key=True),
        sa.Column("view_count", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "faq_feedback",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("org_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("site_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("created_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "faq_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("faq_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("helpful", sa.Boolean(), nullable=False),
        sa.Column("reason", sa.String(length=32), nullable=True),
        sa.UniqueConstraint("faq_id", "member_id", name="uq_faq_feedback_faq_member"),
        sa.CheckConstraint("reason IS NULL OR reason IN ('not_solved','unclear','outdated')", name="ck_faq_feedback_reason"),
        sa.CheckConstraint("(helpful = true AND reason IS NULL) OR helpful = false", name="ck_faq_feedback_reason_usage"),
    )

    op.create_table(
        "alert_logs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("entity_type", sa.String(length=32), nullable=True),
        sa.Column("entity_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("detail", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("alert_logs")
    op.drop_table("faq_feedback")
    op.drop_table("faq_view_daily")
    op.drop_index("ix_faq_items_answer_trgm", table_name="faq_items")
    op.drop_index("ix_faq_items_question_trgm", table_name="faq_items")
    op.drop_index("ix_faq_items_category_status", table_name="faq_items")
    op.drop_table("faq_items")
