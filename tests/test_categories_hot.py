from __future__ import annotations

from datetime import timedelta

from sqlalchemy import text

MEMBER = {"X-Member-Id": "1f0d6a52-0000-4000-8000-000000000001"}


def test_categories(client):
    response = client.get("/api/mini/faq/categories")
    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["code"] for item in items] == ["benefits", "facilities", "events", "resources", "account"]
    assert all(item["item_count"] == 6 for item in items)


def test_hot_ranking(client):
    from app import clock
    from app.db import SessionLocal

    today = clock.local_date()
    with SessionLocal() as session:
        ids = [row[0] for row in session.execute(text("SELECT id FROM faq_items ORDER BY question LIMIT 12"))]
        for index, faq_id in enumerate(ids):
            for offset in range(3):
                session.execute(
                    text(
                        "INSERT INTO faq_view_daily (faq_id, view_date, view_count) "
                        "VALUES (:faq_id, :day, :count)"
                    ),
                    {"faq_id": faq_id, "day": today - timedelta(days=offset), "count": 100 - index},
                )
        session.commit()

    response = client.get("/api/mini/faq/hot")
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == 10
    counts = [item["view_count_30d"] for item in items]
    assert counts == sorted(counts, reverse=True)
    assert counts[0] == 300


def test_listing_pagination(client):
    first = client.get("/api/mini/faq", params={"limit": 10, "category": "events"})
    assert first.status_code == 200
    body = first.json()
    assert len(body["items"]) == 6
    assert body["next_cursor"] is None

    page = client.get("/api/mini/faq", params={"limit": 4})
    body = page.json()
    assert len(body["items"]) == 4
    assert body["next_cursor"]

    second = client.get("/api/mini/faq", params={"limit": 4, "cursor": body["next_cursor"]})
    assert second.status_code == 200
    assert len(second.json()["items"]) == 4
    assert {item["id"] for item in second.json()["items"]}.isdisjoint({item["id"] for item in body["items"]})

    bad = client.get("/api/mini/faq", params={"cursor": "not-a-cursor"})
    assert bad.status_code == 422
    assert bad.json()["error_code"] == "INVALID_CURSOR"

    bad_category = client.get("/api/mini/faq", params={"category": "unknown"})
    assert bad_category.status_code == 422
    assert bad_category.json()["error_code"] == "INVALID_CATEGORY"
