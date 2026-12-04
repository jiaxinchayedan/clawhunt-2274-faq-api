"""Print the real query plan for the FAQ keyword search.

Usage:
    DATABASE_URL=postgresql+psycopg://... python scripts/explain_search.py --seed 2000
    DATABASE_URL=... python scripts/explain_search.py            # explain as-is

With only the 30 fixtures PostgreSQL correctly prefers a sequential scan; the
GIN index takes over once the table grows. Both plans are captured in
docs/explain.txt so the README claim is reproducible.
"""

from __future__ import annotations

import argparse
import random
import sys
import uuid
from pathlib import Path

from sqlalchemy import text

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.db import SessionLocal  # noqa: E402

QUERY = """
SELECT f.id, f.question, f.answer_html,
       similarity(f.question, :q) AS sim,
       (f.question ILIKE :like) AS title_hit,
       COALESCE(v.views_30d, 0) AS views_30d
  FROM faq_items f
  LEFT JOIN (
        SELECT faq_id, SUM(view_count) AS views_30d
          FROM faq_view_daily
         WHERE view_date >= (CURRENT_DATE - INTERVAL '29 days')
         GROUP BY faq_id
       ) v ON v.faq_id = f.id
 WHERE f.status = 'published'
   AND f.deleted_at IS NULL
   AND (f.question ILIKE :like OR f.answer_html ILIKE :like OR f.question % :q)
 ORDER BY title_hit DESC, sim DESC, views_30d DESC, f.created_at DESC
 LIMIT 10
"""

WORDS = ["报名", "会议室", "资源对接", "会员权益", "账号安全", "活动", "停车", "发票", "积分", "隐私"]


def bulk_seed(count: int) -> None:
    """Bulk-insert synthetic rows so the planner sees a realistic table size."""

    with SessionLocal() as session:
        session.execute(
            text(
                """
                INSERT INTO faq_items
                       (id, org_id, site_id, category_code, question, answer_html, status)
                SELECT gen_random_uuid(),
                       '00000000-0000-0000-0000-000000000001'::uuid,
                       '00000000-0000-0000-0000-000000000002'::uuid,
                       (ARRAY['benefits','facilities','events','resources','account'])[1 + g % 5],
                       CASE WHEN g % 500 = 0
                            THEN '报名常见问题 ' || g || '：如何办理与注意事项'
                            ELSE (ARRAY['会议室','资源对接','会员权益','账号安全','活动','停车','发票','积分'])[1 + g % 8]
                                 || '常见问题 ' || g || '：如何办理与注意事项'
                       END,
                       '<p>关于办理流程的说明 ' || g || '，请按页面提示提交。</p>',
                       'published'
                  FROM generate_series(1, :count) AS g
                """
            ),
            {"count": count},
        )
        session.commit()
    print(f"bulk seeded {count} synthetic rows")


def seed(count: int) -> None:
    random.seed(42)
    with SessionLocal() as session:
        for index in range(count):
            word = WORDS[index % len(WORDS)]
            session.execute(
                text(
                    "INSERT INTO faq_items (id, org_id, site_id, category_code, question, answer_html, status) "
                    "VALUES (:id, :org, :site, :category, :question, :answer, 'published')"
                ),
                {
                    "id": uuid.uuid4(),
                    "org": uuid.UUID("00000000-0000-0000-0000-000000000001"),
                    "site": uuid.UUID("00000000-0000-0000-0000-000000000002"),
                    "category": ["benefits", "facilities", "events", "resources", "account"][index % 5],
                    "question": f"{word}常见问题 {index:04d}：如何办理与注意事项",
                    "answer": f"<p>关于{word}的说明 {index:04d}，请按流程提交。</p>",
                },
            )
        session.commit()
    print(f"seeded {count} synthetic rows")


def explain() -> None:
    with SessionLocal() as session:
        session.execute(text("SET LOCAL pg_trgm.similarity_threshold = 0.15"))
        session.execute(text("ANALYZE faq_items"))
        rows = session.execute(
            text("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + QUERY),
            {"q": "报名", "like": "%报名%"},
        ).all()
    for row in rows:
        print(row[0])


def explain_trgm_predicate() -> None:
    """Show the plan for the indexable trigram branch alone."""

    with SessionLocal() as session:
        session.execute(text("SELECT set_config('pg_trgm.similarity_threshold', '0.15', true)"))
        session.execute(text("ANALYZE faq_items"))
        rows = session.execute(
            text("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) SELECT id FROM faq_items WHERE question % :q"),
            {"q": "报名"},
        ).all()
    for row in rows:
        print(row[0])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--bulk", type=int, default=0)
    parser.add_argument("--trgm-only", action="store_true")
    args = parser.parse_args()
    if args.bulk:
        bulk_seed(args.bulk)
    if args.seed:
        seed(args.seed)
    if args.trgm_only:
        explain_trgm_predicate()
    else:
        explain()
