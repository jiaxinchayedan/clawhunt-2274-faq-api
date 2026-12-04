"""ORM models for the mini-app FAQ service.

Business tables carry the platform-wide audit columns:
id, org_id, site_id, created_at, created_by, updated_at, deleted_at (soft delete).
alert_logs is an operational audit table (not a business table); it records
that a contact-detail scrub fired, never the matched value itself.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

CATEGORY_CODES = ("benefits", "facilities", "events", "resources", "account")
CATEGORY_NAMES = {
    "benefits": "会员权益",
    "facilities": "空间与设施",
    "events": "活动报名",
    "resources": "资源对接",
    "account": "账号与隐私",
}
FEEDBACK_REASONS = ("not_solved", "unclear", "outdated")


class Base(DeclarativeBase):
    pass


class FaqItem(Base):
    __tablename__ = "faq_items"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    category_code: Mapped[str] = mapped_column(String(32), nullable=False)
    question: Mapped[str] = mapped_column(String(200), nullable=False)
    answer_html: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="published")

    __table_args__ = (
        CheckConstraint(
            "category_code IN ('benefits','facilities','events','resources','account')",
            name="ck_faq_items_category",
        ),
        CheckConstraint("status IN ('draft','published')", name="ck_faq_items_status"),
        Index("ix_faq_items_category_status", "category_code", "status"),
        Index(
            "ix_faq_items_question_trgm",
            "question",
            postgresql_using="gin",
            postgresql_ops={"question": "gin_trgm_ops"},
        ),
        Index(
            "ix_faq_items_answer_trgm",
            "answer_html",
            postgresql_using="gin",
            postgresql_ops={"answer_html": "gin_trgm_ops"},
        ),
    )


class FaqViewDaily(Base):
    """Daily aggregation of article views; hot ranking sums the last 30 days."""

    __tablename__ = "faq_view_daily"

    faq_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("faq_items.id", ondelete="CASCADE"), primary_key=True
    )
    view_date: Mapped[date] = mapped_column(Date, primary_key=True)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class FaqFeedback(Base):
    __tablename__ = "faq_feedback"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    faq_id: Mapped[uuid.UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("faq_items.id", ondelete="CASCADE"), nullable=False
    )
    member_id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), nullable=False)
    helpful: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(32))

    __table_args__ = (
        UniqueConstraint("faq_id", "member_id", name="uq_faq_feedback_faq_member"),
        CheckConstraint(
            "reason IS NULL OR reason IN ('not_solved','unclear','outdated')",
            name="ck_faq_feedback_reason",
        ),
        CheckConstraint("(helpful = true AND reason IS NULL) OR helpful = false", name="ck_faq_feedback_reason_usage"),
    )


class AlertLog(Base):
    """Operational alert trail: event type + hit type, never the raw contact value."""

    __tablename__ = "alert_logs"

    id: Mapped[uuid.UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_type: Mapped[str | None] = mapped_column(String(32))
    entity_id: Mapped[uuid.UUID | None] = mapped_column(PGUUID(as_uuid=True))
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
