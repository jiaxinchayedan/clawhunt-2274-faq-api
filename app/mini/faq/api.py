"""FAQ routes for the member mini app."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy.orm import Session

from app import clock
from app.config import load_settings
from app.db import get_db
from app.errors import ApiError
from app.mini.faq import service
from app.mini.faq.schemas import FeedbackIn
from app.mini.faq.search import search as search_rows
from app.mini.faq.views import NullDeduper, record_view, views_in_window

router = APIRouter(prefix="/api/mini/faq", tags=["mini-faq"])
settings = load_settings()


def _identity(
    x_member_id: str | None = Header(default=None, alias="X-Member-Id"),
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
) -> tuple[uuid.UUID | None, str]:
    member: uuid.UUID | None = None
    if x_member_id:
        try:
            member = uuid.UUID(x_member_id)
        except ValueError as exc:
            raise ApiError(401, "INVALID_MEMBER_ID", "X-Member-Id 不是合法 UUID") from exc
    viewer_key = str(member) if member else (x_device_id or "").strip()
    if not viewer_key:
        raise ApiError(401, "IDENTITY_REQUIRED", "需要 X-Member-Id 或 X-Device-Id")
    return member, viewer_key


def _deduper(request: Request):
    return getattr(request.app.state, "view_deduper", NullDeduper())


@router.get("/categories")
def categories(db: Session = Depends(get_db)) -> dict:
    return {"items": service.list_categories(db)}


@router.get("/hot")
def hot(db: Session = Depends(get_db)) -> dict:
    return {"items": service.hot_items(db, settings.hot_window_days, limit=10)}


@router.get("/search")
def search(
    q: str = Query(..., description="2–50 个字符"),
    db: Session = Depends(get_db),
) -> dict:
    query = q.strip()
    if len(query) < 2 or len(query) > 50:
        raise ApiError(422, "INVALID_QUERY", "q 长度须为 2–50 个字符")
    items = search_rows(db, query)
    return {
        "query": query,
        "items": [
            {
                "id": row["id"],
                "question": row["question"],
                "snippet": row["snippet"],
                "similarity": row["similarity"],
            }
            for row in items
        ],
        "suggest_handoff": len(items) == 0,
    }


@router.get("")
def listing(
    category: str | None = None,
    cursor: str | None = None,
    limit: int = 10,
    db: Session = Depends(get_db),
) -> dict:
    return service.list_items(db, category, cursor, limit)


@router.get("/{faq_id}")
def detail(
    faq_id: uuid.UUID,
    request: Request,
    db: Session = Depends(get_db),
    identity: tuple[uuid.UUID | None, str] = Depends(_identity),
) -> dict:
    _, viewer_key = identity
    item = service.get_item(db, faq_id)
    counted = record_view(db, item.id, viewer_key, _deduper(request), settings.view_dedupe_seconds)
    answer_html = service.sanitized_answer(db, item)
    db.flush()
    return {
        "id": item.id,
        "category_code": item.category_code,
        "question": item.question,
        "answer_html": answer_html,
        "related": service.related_items(db, item),
        "view_count_30d": views_in_window(db, item.id, settings.hot_window_days),
        "counted": counted,
        "viewed_at": clock.now_utc(),
    }


@router.post("/{faq_id}/feedback")
def feedback(
    faq_id: uuid.UUID,
    payload: FeedbackIn,
    db: Session = Depends(get_db),
    identity: tuple[uuid.UUID | None, str] = Depends(_identity),
) -> dict:
    member_id, _ = identity
    if member_id is None:
        raise ApiError(401, "MEMBER_REQUIRED", "反馈需要登录会员")
    item = service.get_item(db, faq_id)
    result = service.upsert_feedback(db, item, member_id, payload.helpful, payload.reason)
    return {
        "faq_id": result["faq_id"],
        "helpful": result["helpful"],
        "reason": result["reason"],
        "created": result["created"],
    }
