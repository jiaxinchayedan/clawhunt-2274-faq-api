"""Load the 30 fictional FAQ fixtures (and optional demo view counts)."""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import timedelta
from pathlib import Path

from sqlalchemy import delete

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import clock
from app.db import SessionLocal
from app.models import AlertLog, FaqFeedback, FaqItem, FaqViewDaily

FIXTURE_PATH = Path(__file__).resolve().parents[1] / "fixtures" / "faq_30.json"


def load_fixtures(with_views: bool = False) -> int:
    payload = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
    with SessionLocal() as session:
        session.execute(delete(FaqFeedback))
        session.execute(delete(FaqViewDaily))
        session.execute(delete(AlertLog))
        session.execute(delete(FaqItem))
        for row in payload:
            session.add(
                FaqItem(
                    id=uuid.UUID(row["id"]),
                    org_id=uuid.UUID("00000000-0000-0000-0000-000000000001"),
                    site_id=uuid.UUID("00000000-0000-0000-0000-000000000002"),
                    category_code=row["category_code"],
                    question=row["question"],
                    answer_html=row["answer_html"],
                    status=row.get("status", "published"),
                )
            )
        if with_views:
            today = clock.local_date()
            for offset, row in enumerate(payload[:12]):
                base = 120 - offset * 7
                for day in range(5):
                    session.add(
                        FaqViewDaily(
                            faq_id=uuid.UUID(row["id"]),
                            view_date=today - timedelta(days=day),
                            view_count=max(1, base - day * 3),
                        )
                    )
        session.commit()
    return len(payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--with-views", action="store_true", help="also seed demo view counts")
    args = parser.parse_args()
    count = load_fixtures(with_views=args.with_views)
    print(f"loaded {count} faq fixtures (with_views={args.with_views})")
