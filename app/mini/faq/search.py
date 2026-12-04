"""pg_trgm based keyword search.

Why pg_trgm instead of tsvector: Chinese has no whitespace tokenisation, so
``to_tsvector('simple', ...)`` treats a run of Han characters as one token and
a two-character query like 「报名」 misses most titles. Trigrams index the
substrings directly, work for 2-character queries and tolerate small wording
differences. At the 30-500 row scale of this module sequential scan would also
be fast, but the GIN index keeps the plan stable when the knowledge base grows.
"""

from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

from app import clock
from app.mini.faq.sanitize import safe_plain_text

SIMILARITY_THRESHOLD = 0.15
SNIPPET_WIDTH = 80


def highlight_snippet(raw_text: str, query: str, width: int = SNIPPET_WIDTH) -> str:
    """Escape first, then wrap hits in <mark>; never inject raw HTML."""

    import html as html_lib

    text_value = safe_plain_text(raw_text)
    escaped = html_lib.escape(text_value, quote=False)
    escaped_query = html_lib.escape(query, quote=False)

    position = text_value.lower().find(query.lower())
    if position < 0:
        snippet = escaped[:width]
    else:
        start = max(0, position - width // 2)
        end = min(len(text_value), start + width)
        start = max(0, end - width)
        snippet = html_lib.escape(text_value[start:end], quote=False)

    if not escaped_query:
        return snippet
    return re.sub(
        "(" + re.escape(escaped_query) + ")",
        r"<mark>\1</mark>",
        snippet,
        flags=re.IGNORECASE,
    )


def search(db: Session, query: str, limit: int = 10) -> list[dict]:
    """Title hits first, then trigram similarity, then 30-day views."""

    # The % operator (not similarity()) is what a pg_trgm GIN index can serve.
    db.execute(
        text("SELECT set_config('pg_trgm.similarity_threshold', :threshold, true)"),
        {"threshold": str(SIMILARITY_THRESHOLD)},
    )
    statement = text(
        """
        SELECT f.id,
               f.question,
               f.answer_html,
               similarity(f.question, :q) AS sim,
               (f.question ILIKE :like) AS title_hit,
               COALESCE(v.views_30d, 0) AS views_30d
          FROM faq_items f
          LEFT JOIN (
                SELECT faq_id, SUM(view_count) AS views_30d
                  FROM faq_view_daily
                 WHERE view_date >= :window_start
                 GROUP BY faq_id
               ) v ON v.faq_id = f.id
         WHERE f.status = 'published'
           AND f.deleted_at IS NULL
           AND (
                f.question ILIKE :like
                OR f.answer_html ILIKE :like
                OR f.question % :q
               )
         ORDER BY title_hit DESC, sim DESC, views_30d DESC, f.created_at DESC
         LIMIT :limit
        """
    )
    rows = db.execute(
        statement,
        {
            "q": query,
            "like": f"%{query}%",
            "limit": limit,
            "window_start": clock.local_date() - timedelta(days=29),
        },
    ).mappings()

    results: list[dict] = []
    for row in rows:
        answer_text = safe_plain_text(row["answer_html"])
        # Prefer the answer for the snippet; fall back to the question when the
        # hit exists only in the title, so every row carries a highlighted match.
        source = row["answer_html"] if query.lower() in answer_text.lower() else row["question"]
        results.append(
            {
                "id": row["id"],
                "question": row["question"],
                "snippet": highlight_snippet(source, query),
                "similarity": round(float(row["sim"]), 4),
                "title_hit": bool(row["title_hit"]),
            }
        )
    return results
