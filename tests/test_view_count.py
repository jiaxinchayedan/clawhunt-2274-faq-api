from __future__ import annotations

from sqlalchemy import text

MEMBER = {"X-Member-Id": "1f0d6a52-0000-4000-8000-000000000001"}
OTHER = {"X-Member-Id": "2f0d6a52-0000-4000-8000-000000000002"}


def _item_id(client) -> str:
    response = client.get("/api/mini/faq", params={"limit": 50})
    for item in response.json()["items"]:
        if item["question"].startswith("会员积分"):
            return item["id"]
    raise AssertionError("fixture missing")


def _views(client, item_id: str) -> int:
    response = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    assert response.status_code == 200
    return response.json()["view_count_30d"]


def test_view_dedupe(client, freeze):
    freeze(0)
    item_id = _item_id(client)

    first = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    second = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    third = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    assert [first.json()["counted"], second.json()["counted"], third.json()["counted"]] == [True, False, False]

    views_after_3_opens = _views(client, item_id)
    assert views_after_3_opens == 1

    freeze(601)
    fourth = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    assert fourth.json()["counted"] is True
    views_after_window = fourth.json()["view_count_30d"]
    print(f"views_after_3_opens={views_after_3_opens} views_after_window={views_after_window}")
    assert views_after_window == 2

    fifth = client.get(f"/api/mini/faq/{item_id}", headers=OTHER)
    assert fifth.json()["counted"] is True
    assert fifth.json()["view_count_30d"] == 3
