"""Single source of 'now'. Tests freeze time by monkeypatching now_utc."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

SHANGHAI = timezone(timedelta(hours=8))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def local_date(now: datetime | None = None) -> date:
    return (now or now_utc()).astimezone(SHANGHAI).date()
