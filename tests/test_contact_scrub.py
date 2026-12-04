from __future__ import annotations

import re

from sqlalchemy import text

from app.mini.faq.sanitize import NOTICE, sanitize_answer_html

MEMBER = {"X-Member-Id": "1f0d6a52-0000-4000-8000-000000000001"}
PHONE = "13800000000"


def _item_id(client) -> str:
    response = client.get("/api/mini/faq", params={"limit": 50})
    for item in response.json()["items"]:
        if item["question"].startswith("报名遇到问题"):
            return item["id"]
    raise AssertionError("fixture missing")


def test_phone_replaced(client):
    from app.db import SessionLocal

    item_id = _item_id(client)
    response = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    assert response.status_code == 200
    answer = response.json()["answer_html"]

    phone_leaked = PHONE in answer or bool(re.search(r"\d{7,}", answer))
    with SessionLocal() as session:
        alert_rows = session.execute(
            text("SELECT count(*) FROM alert_logs WHERE event_type = 'faq_contact_scrubbed'")
        ).scalar_one()

    print(f"phone_leaked={phone_leaked} alert_rows={alert_rows}")
    assert phone_leaked is False
    assert NOTICE in answer
    assert alert_rows == 1

    stored = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER).json()["answer_html"]
    assert PHONE not in stored
