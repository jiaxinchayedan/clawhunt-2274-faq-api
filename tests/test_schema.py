"""Schema-level checks for the platform-wide hard requirements."""

from __future__ import annotations

import json
import uuid
from collections import Counter
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal

UNIFIED = {"id", "org_id", "site_id", "created_at", "created_by", "updated_at", "deleted_at"}


def test_business_tables_have_unified_columns(seeded):
    with SessionLocal() as session:
        for table in ("faq_items", "faq_feedback"):
            columns = {
                row[0]
                for row in session.execute(
                    text(
                        "SELECT column_name FROM information_schema.columns WHERE table_name = :table"
                    ),
                    {"table": table},
                )
            }
            assert UNIFIED <= columns, (table, UNIFIED - columns)


def test_trigram_indexes_are_gin(seeded):
    with SessionLocal() as session:
        definitions = session.execute(
            text(
                "SELECT indexname, indexdef FROM pg_indexes "
                "WHERE tablename = 'faq_items' AND indexname LIKE '%trgm%'"
            )
        ).all()
    assert {row[0] for row in definitions} == {"ix_faq_items_question_trgm", "ix_faq_items_answer_trgm"}
    assert all("gin_trgm_ops" in row[1] for row in definitions)


def test_fixture_shape_is_30_in_five_categories():
    payload = json.loads(
        (Path(__file__).resolve().parents[1] / "fixtures" / "faq_30.json").read_text(encoding="utf-8")
    )
    assert len(payload) == 30
    counts = Counter(item["category_code"] for item in payload)
    assert counts == {"benefits": 6, "facilities": 6, "events": 6, "resources": 6, "account": 6}
    assert all(item["status"] == "published" for item in payload)


def test_draft_items_are_not_visible(seeded, client):
    with SessionLocal() as session:
        session.execute(
            text(
                "INSERT INTO faq_items (id, org_id, site_id, category_code, question, answer_html, status) "
                "VALUES (:id, :org, :site, 'events', '报名草稿不应出现', '<p>draft</p>', 'draft')"
            ),
            {
                "id": uuid.uuid4(),
                "org": uuid.UUID("00000000-0000-0000-0000-000000000001"),
                "site": uuid.UUID("00000000-0000-0000-0000-000000000002"),
            },
        )
        session.commit()

    listing = client.get("/api/mini/faq", params={"limit": 50}).json()["items"]
    assert all("草稿" not in item["question"] for item in listing)
    search = client.get("/api/mini/faq/search", params={"q": "草稿"}).json()
    assert search["items"] == []


def test_feedback_unique_constraint(seeded):
    with SessionLocal() as session:
        faq_id = session.execute(text("SELECT id FROM faq_items LIMIT 1")).scalar_one()
        member = uuid.uuid4()
        common = {
            "id": uuid.uuid4(),
            "org": uuid.UUID("00000000-0000-0000-0000-000000000001"),
            "site": uuid.UUID("00000000-0000-0000-0000-000000000002"),
            "faq": faq_id,
            "member": member,
        }
        session.execute(
            text(
                "INSERT INTO faq_feedback (id, org_id, site_id, faq_id, member_id, helpful) "
                "VALUES (:id, :org, :site, :faq, :member, true)"
            ),
            common,
        )
        with pytest.raises(IntegrityError):
            session.execute(
                text(
                    "INSERT INTO faq_feedback (id, org_id, site_id, faq_id, member_id, helpful) "
                    "VALUES (:id2, :org, :site, :faq, :member, false)"
                ),
                {**common, "id2": uuid.uuid4()},
            )
        session.rollback()
