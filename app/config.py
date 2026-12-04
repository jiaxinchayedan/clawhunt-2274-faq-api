"""Runtime configuration. Every value comes from environment variables only."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    database_url: str
    redis_url: str | None
    org_id: str
    site_id: str
    view_dedupe_seconds: int
    hot_window_days: int


def load_settings() -> Settings:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if not database_url:
        raise RuntimeError("DATABASE_URL is required")
    return Settings(
        database_url=database_url,
        redis_url=(os.getenv("REDIS_URL") or "").strip() or None,
        org_id=os.getenv("DEFAULT_ORG_ID", "00000000-0000-0000-0000-000000000001"),
        site_id=os.getenv("DEFAULT_SITE_ID", "00000000-0000-0000-0000-000000000002"),
        view_dedupe_seconds=int(os.getenv("FAQ_VIEW_DEDUPE_SECONDS", "600")),
        hot_window_days=int(os.getenv("FAQ_HOT_WINDOW_DAYS", "30")),
    )
