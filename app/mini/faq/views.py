"""View de-duplication and daily aggregation.

Redis key: faq:view:{faq_id}:{viewer}, written with SET NX EX 600. The stored
value is the acquisition timestamp (not a constant) so the 10-minute window is
evaluated against the application clock: tests can freeze time and still
exercise the real Redis semantics, while EX keeps expired keys from piling up.
"""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app import clock
from app.config import Settings
from app.models import AlertLog, FaqViewDaily

logger = logging.getLogger(__name__)


class DedupeUnavailable(RuntimeError):
    """Raised when the dedupe store cannot be reached."""


class NullDeduper:
    """Used only when REDIS_URL is absent; every view counts and startup warns."""

    def acquire(self, faq_id: str, viewer_key: str) -> bool:  # noqa: ARG002
        return True


class RedisViewDeduper:
    def __init__(self, client, ttl_seconds: int) -> None:
        self._client = client
        self._ttl = ttl_seconds

    @staticmethod
    def _key(faq_id: str, viewer_key: str) -> str:
        return f"faq:view:{faq_id}:{viewer_key}"

    def acquire(self, faq_id: str, viewer_key: str) -> bool:
        key = self._key(faq_id, viewer_key)
        now = clock.now_utc()
        payload = now.isoformat()
        try:
            if self._client.set(key, payload, nx=True, ex=self._ttl):
                return True
            previous = self._client.get(key)
            if previous is None:
                return bool(self._client.set(key, payload, nx=True, ex=self._ttl))
            try:
                previous_at = datetime.fromisoformat(previous)
            except (TypeError, ValueError):
                self._client.set(key, payload, xx=True, ex=self._ttl)
                return True
            if (now - previous_at).total_seconds() >= self._ttl:
                self._client.set(key, payload, xx=True, ex=self._ttl)
                return True
            return False
        except Exception as exc:  # redis.exceptions.RedisError and friends
            raise DedupeUnavailable(str(exc)) from exc


def build_deduper(settings: Settings):
    if not settings.redis_url:
        logger.warning("REDIS_URL is not set; FAQ view de-duplication is disabled")
        return NullDeduper()
    import redis

    client = redis.Redis.from_url(settings.redis_url, decode_responses=True)
    return RedisViewDeduper(client, settings.view_dedupe_seconds)


def record_view(
    db: Session,
    faq_id: uuid.UUID,
    viewer_key: str,
    deduper,
    ttl_seconds: int,
) -> bool:
    """Return True when this open should be counted."""

    try:
        counted = deduper.acquire(str(faq_id), viewer_key)
    except DedupeUnavailable as exc:
        db.add(
            AlertLog(
                event_type="faq_view_dedupe_unavailable",
                entity_type="faq_item",
                entity_id=faq_id,
                detail={"error": type(exc).__name__},
            )
        )
        logger.warning("view dedupe unavailable for %s: %s", faq_id, exc)
        counted = True

    if not counted:
        return False

    today = clock.local_date()
    statement = pg_insert(FaqViewDaily).values(faq_id=faq_id, view_date=today, view_count=1)
    statement = statement.on_conflict_do_update(
        index_elements=[FaqViewDaily.faq_id, FaqViewDaily.view_date],
        set_={"view_count": FaqViewDaily.view_count + 1},
    )
    db.execute(statement)
    return True


def views_in_window(db: Session, faq_id: uuid.UUID, window_days: int) -> int:
    today = clock.local_date()
    start = today - timedelta(days=window_days - 1)
    total = db.execute(
        select(func.coalesce(func.sum(FaqViewDaily.view_count), 0)).where(
            FaqViewDaily.faq_id == faq_id,
            FaqViewDaily.view_date >= start,
        )
    ).scalar_one()
    return int(total)
