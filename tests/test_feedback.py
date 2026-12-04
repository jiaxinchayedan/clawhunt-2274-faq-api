from __future__ import annotations

MEMBER = {"X-Member-Id": "1f0d6a52-0000-4000-8000-000000000001"}


def _item_id(client) -> str:
    response = client.get("/api/mini/faq", params={"limit": 50})
    for item in response.json()["items"]:
        if item["question"].startswith("空间开放时间"):
            return item["id"]
    raise AssertionError("fixture missing")


def test_feedback_upsert(client):
    item_id = _item_id(client)

    first = client.post(
        f"/api/mini/faq/{item_id}/feedback",
        headers=MEMBER,
        json={"helpful": False, "reason": "not_solved"},
    )
    assert first.status_code == 200
    assert first.json()["created"] is True
    assert first.json()["reason"] == "not_solved"

    second = client.post(
        f"/api/mini/faq/{item_id}/feedback",
        headers=MEMBER,
        json={"helpful": True},
    )
    assert second.status_code == 200
    assert second.json()["created"] is False
    assert second.json()["reason"] is None


def test_feedback_validation(client):
    item_id = _item_id(client)

    bad_reason = client.post(
        f"/api/mini/faq/{item_id}/feedback",
        headers=MEMBER,
        json={"helpful": False, "reason": "whatever"},
    )
    assert bad_reason.status_code == 422
    assert bad_reason.json()["error_code"] == "INVALID_FEEDBACK_REASON"

    reason_with_helpful = client.post(
        f"/api/mini/faq/{item_id}/feedback",
        headers=MEMBER,
        json={"helpful": True, "reason": "unclear"},
    )
    assert reason_with_helpful.status_code == 422

    anonymous = client.post(
        f"/api/mini/faq/{item_id}/feedback",
        headers={"X-Device-Id": "device-abc"},
        json={"helpful": True},
    )
    assert anonymous.status_code == 401
    assert anonymous.json()["error_code"] == "MEMBER_REQUIRED"
