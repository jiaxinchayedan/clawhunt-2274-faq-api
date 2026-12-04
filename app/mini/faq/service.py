"""FAQ domain services: categories, listing, hot, detail, feedback."""

from __future__ import annotations

import base64
import binascii
import json
import uuid
from datetime import datetime, timedelta

from sqlalchemy import desc, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app import clock
from app.errors import ApiError
from app.mini.faq.sanitize import sanitize_answer_html, summarize
from app.models import (
    CATEGORY_CODES,
    CATEGORY_NAMES,
    FEEDBACK_REASONS,
    FaqFeedback,
    FaqItem,
    FaqViewDaily,
    AlertLog,
)

DEFAULT_PAGE_SIZE = 10
MAX_PAGE_SIZE = 50


def list_categories(db: Session) -> list[dict]:
    rows = db.execute(
        select(FaqItem.category_code, func.count(FaqItem.id))
        .where(FaqItem.status == "published", FaqItem.deleted_at.is_(None))
        .group_by(FaqItem.category_code)
    ).all()
    counts = {code: int(count) for code, count in rows}
    return [
        {"code": code, "name": CATEGORY_NAMES[code], "item_count": counts.get(code, 0)}
        for code in CATEGORY_CODES
    ]


def _encode_cursor(created_at: datetime, item_id: uuid.UUID) -> str:
    payload = json.dumps({"t": created_at.isoformat(), "i": str(item_id)}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode("utf-8")).decode("ascii")


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        raw = base64.urlsafe_b64decode(cursor.encode("ascii")).decode("utf-8")
        parsed = json.loads(raw)
        return datetime.fromisoformat(parsed["t"]), uuid.UUID(parsed["i"])
    except (ValueError, KeyError, TypeError, binascii.Error, UnicodeDecodeError) as exc:
        raise ApiError(422, "INVALID_CURSOR", "cursor 无法解析") from exc


def list_items(db: Session, category: str | None, cursor: str | None, limit: int) -> dict:
    if category is not None and category not in CATEGORY_CODES:
        raise ApiError(422, "INVALID_CATEGORY", "未知分类")
    if limit < 1 or limit > MAX_PAGE_SIZE:
        raise ApiError(422, "INVALID_LIMIT", f"limit 需在 1–{MAX_PAGE_SIZE} 之间")

    statement = select(FaqItem).where(FaqItem.status == "published", FaqItem.deleted_at.is_(None))
    if category:
        statement = statement.where(FaqItem.category_code == category)
    if cursor:
        cursor_at, cursor_id = _decode_cursor(cursor)
        statement = statement.where(
            (FaqItem.created_at < cursor_at)
            | ((FaqItem.created_at == cursor_at) & (FaqItem.id < cursor_id))
        )
    statement = statement.order_by(desc(FaqItem.created_at), desc(FaqItem.id)).limit(limit + 1)

    rows = list(db.execute(statement).scalars())
    has_more = len(rows) > limit
    rows = rows[:limit]
    next_cursor = _encode_cursor(rows[-1].created_at, rows[-1].id) if has_more and rows else None
    return {
        "items": [
            {"id": item.id, "question": item.question, "summary": summarize(item.answer_html)}
            for item in rows
        ],
        "next_cursor": next_cursor,
    }


def hot_items(db: Session, window_days: int, limit: int = 10) -> list[dict]:
    today = clock.local_date()
    start = today - timedelta(days=window_days - 1)
    statement = (
        select(FaqItem, func.coalesce(func.sum(FaqViewDaily.view_count), 0).label("views"))
        .join(FaqViewDaily, FaqViewDaily.faq_id == FaqItem.id)
        .where(
            FaqItem.status == "published",
            FaqItem.deleted_at.is_(None),
            FaqViewDaily.view_date >= start,
        )
        .group_by(FaqItem.id)
        .order_by(desc("views"), desc(FaqItem.created_at))
        .limit(limit)
    )
    return [
        {
            "id": item.id,
            "question": item.question,
            "summary": summarize(item.answer_html),
            "view_count_30d": int(views),
        }
        for item, views in db.execute(statement).all()
    ]


def get_item(db: Session, faq_id: uuid.UUID) -> FaqItem:
    item = db.execute(
        select(FaqItem).where(
            FaqItem.id == faq_id,
            FaqItem.status == "published",
            FaqItem.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if item is None:
        raise ApiError(404, "FAQ_NOT_FOUND", "条目不存在或未发布")
    return item


def related_items(db: Session, item: FaqItem, limit: int = 3) -> list[dict]:
    rows = db.execute(
        select(FaqItem)
        .where(
            FaqItem.category_code == item.category_code,
            FaqItem.id != item.id,
            FaqItem.status == "published",
            FaqItem.deleted_at.is_(None),
        )
        .order_by(desc(FaqItem.created_at), desc(FaqItem.id))
        .limit(limit)
    ).scalars()
    return [{"id": row.id, "question": row.question} for row in rows]


def sanitized_answer(db: Session, item: FaqItem) -> str:
    cleaned, hits = sanitize_answer_html(item.answer_html)
    if hits:
        db.add(
            AlertLog(
                event_type="faq_contact_scrubbed",
                entity_type="faq_item",
                entity_id=item.id,
                detail={"hit_types": hits},
            )
        )
    return cleaned


def upsert_feedback(
    db: Session, item: FaqItem, member_id: uuid.UUID, helpful: bool, reason: str | None
) -> dict:
    if helpful and reason is not None:
        raise ApiError(422, "INVALID_FEEDBACK_REASON", "helpful=true 时不接受原因")
    if reason is not None and reason not in FEEDBACK_REASONS:
        raise ApiError(422, "INVALID_FEEDBACK_REASON", "未知原因枚举")

    existing = db.execute(
        select(FaqFeedback).where(FaqFeedback.faq_id == item.id, FaqFeedback.member_id == member_id)
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            FaqFeedback(
                faq_id=item.id,
                member_id=member_id,
                helpful=helpful,
                reason=reason,
                org_id=item.org_id,
                site_id=item.site_id,
                created_by=member_id,
            )
        )
        created = True
    else:
        existing.helpful = helpful
        existing.reason = reason
        created = False
    db.flush()
    return {"faq_id": item.id, "helpful": helpful, "reason": reason, "created": created}
