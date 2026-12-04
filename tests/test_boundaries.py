"""Boundary tests kept separate so each promised evidence command keeps its
expected test count (search=2, view=1, scrub=1)."""

from __future__ import annotations

from sqlalchemy import text

from app.mini.faq.sanitize import NOTICE, sanitize_answer_html

MEMBER = {"X-Member-Id": "1f0d6a52-0000-4000-8000-000000000001"}
PHONE = "13800000000"


def _detail_item_id(client) -> str:
    response = client.get("/api/mini/faq", params={"limit": 50})
    for item in response.json()["items"]:
        if item["question"].startswith("空间开放时间"):
            return item["id"]
    raise AssertionError("fixture missing")


def _signup_item_id(client) -> str:
    response = client.get("/api/mini/faq", params={"limit": 50})
    for item in response.json()["items"]:
        if item["question"].startswith("会员积分"):
            return item["id"]
    raise AssertionError("fixture missing")


def test_detail_and_related(client):
    item_id = _signup_item_id(client)
    response = client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    assert response.status_code == 200
    data = response.json()
    assert data["question"].startswith("会员积分")
    assert data["answer_html"].startswith("<p>")
    assert len(data["related"]) == 3
    assert all(entry["id"] != item_id for entry in data["related"])

    missing = client.get("/api/mini/faq/00000000-0000-4000-8000-0000000000ff", headers=MEMBER)
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "FAQ_NOT_FOUND"

    anonymous = client.get(f"/api/mini/faq/{item_id}")
    assert anonymous.status_code == 401


def test_view_rows_are_aggregated_per_day(client, freeze):
    from app.db import SessionLocal

    freeze(0)
    item_id = _signup_item_id(client)
    client.get(f"/api/mini/faq/{item_id}", headers=MEMBER)
    client.get(f"/api/mini/faq/{item_id}", headers={"X-Member-Id": "2f0d6a52-0000-4000-8000-000000000002"})

    with SessionLocal() as session:
        rows = session.execute(
            text("SELECT view_count FROM faq_view_daily WHERE faq_id = :faq_id"), {"faq_id": item_id}
        ).all()
    assert rows == [(2,)]


def test_email_and_wechat_replaced():
    html = (
        "<p>邮箱：service@example.com</p>"
        "<p>微信：wxid_abc12345</p>"
        "<p>正常工作时间内回复。</p>"
    )
    cleaned, hits = sanitize_answer_html(html)
    assert "service@example.com" not in cleaned
    assert "wxid_abc12345" not in cleaned
    assert cleaned.count(NOTICE) == 2
    assert "正常工作时间内回复" in cleaned
    assert set(hits) == {"email", "wechat"}


def test_whitelist_and_relative_links():
    html = (
        '<p><script>alert(1)</script><strong>安全</strong></p>'
        '<p><a href="https://evil.example/x">外部链接</a></p>'
        '<p><a href="/faq/12">站内链接</a></p>'
    )
    cleaned, hits = sanitize_answer_html(html)
    assert "<script" not in cleaned
    assert "evil.example" not in cleaned
    assert 'href="/faq/12"' in cleaned
    assert hits == []


def test_formatted_phone_variants_replaced():
    for value in ("+86 138 0000 0000", "138-0000-0000", "+8613800000000"):
        cleaned, hits = sanitize_answer_html(f"<p>联系电话 {value}，欢迎咨询。</p>")
        assert value not in cleaned
        assert NOTICE in cleaned
        assert "欢迎咨询" in cleaned
        assert hits == ["phone"]


def test_list_and_search_exits_do_not_leak_contacts(client):
    listing = client.get("/api/mini/faq", params={"category": "events", "limit": 20}).json()
    summaries = [item["summary"] for item in listing["items"]]
    assert all(PHONE not in summary for summary in summaries)
    assert any(NOTICE in summary for summary in summaries)

    search = client.get("/api/mini/faq/search", params={"q": "报名"}).json()
    snippets = [item["snippet"] for item in search["items"]]
    assert all(PHONE not in snippet for snippet in snippets)
    assert any(NOTICE in snippet for snippet in snippets)


def test_chinese_wechat_labels_scrubbed():
    for text_value in ("微信号：abc12345", "微信：abc12345", "微信号 abc12345"):
        cleaned, hits = sanitize_answer_html(f"<p>{text_value} 谢谢</p>")
        assert "abc12345" not in cleaned
        assert NOTICE in cleaned
        assert hits == ["wechat"]


def test_residual_long_digit_run_is_masked():
    cleaned, hits = sanitize_answer_html("<p>单号 12345678901234567890 请查收</p>")
    assert "12345678901234567890" not in cleaned
    assert NOTICE in cleaned
    assert "residual_digits" in hits
