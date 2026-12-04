from __future__ import annotations

MEMBER = {"X-Member-Id": "1f0d6a52-0000-4000-8000-000000000001"}


def _item_id(client, question_prefix: str) -> str:
    response = client.get("/api/mini/faq", params={"limit": 50})
    assert response.status_code == 200
    for item in response.json()["items"]:
        if item["question"].startswith(question_prefix):
            return item["id"]
    raise AssertionError(f"fixture not found: {question_prefix}")


def test_search_signup(client):
    response = client.get("/api/mini/faq/search", params={"q": "报名"})
    assert response.status_code == 200
    data = response.json()
    count = len(data["items"])
    first_has_keyword = "报名" in data["items"][0]["question"] if count else False
    print(
        f"q=报名 count={count} first_has_keyword={first_has_keyword} "
        f"suggest_handoff={data['suggest_handoff']}"
    )
    assert count == 3
    assert first_has_keyword is True
    assert data["suggest_handoff"] is False
    assert "<mark>" in data["items"][0]["snippet"]

    second = client.get("/api/mini/faq/search", params={"q": "活动报名"})
    assert second.status_code == 200
    assert second.json()["items"][0]["question"].find("报名") >= 0


def test_empty_and_length(client):
    empty = client.get("/api/mini/faq/search", params={"q": "量子对撞"})
    assert empty.status_code == 200
    assert empty.json()["items"] == []
    assert empty.json()["suggest_handoff"] is True

    for bad in ("报", "x" * 51):
        response = client.get("/api/mini/faq/search", params={"q": bad})
        assert response.status_code == 422
        assert response.json()["error_code"] == "INVALID_QUERY"

    for good in ("报名", "x" * 50):
        response = client.get("/api/mini/faq/search", params={"q": good})
        assert response.status_code == 200, good
