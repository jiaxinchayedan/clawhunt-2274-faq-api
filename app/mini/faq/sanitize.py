"""HTML whitelist cleaning plus contact-detail scrubbing.

Order matters: whitelist first (so injected markup cannot smuggle a match past
the text nodes), then scan for contact details. A paragraph that contains a
phone / e-mail / WeChat id is replaced as a whole with the hand-off notice;
the raw value is never returned and never written to alert_logs.
"""

from __future__ import annotations

import html as html_lib
import re

import bleach

NOTICE = "请通过转人工联系管家团队"

ALLOWED_TAGS = ["p", "ul", "ol", "li", "strong", "em", "a", "br"]
ALLOWED_ATTRIBUTES = {"a": ["href"]}

CONTACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("phone", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    ("wechat", re.compile(r"(?:wxid|wechat|wx)\s*[:：]?\s*[A-Za-z0-9_\-]{4,20}", re.IGNORECASE)),
)

PARAGRAPH_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.DOTALL)
TAG_RE = re.compile(r"<[^>]+>")
EXTERNAL_HREF_RE = re.compile(r'\shref="(?!\/)[^"]*"', re.IGNORECASE)


def _drop_external_links(fragment: str) -> str:
    """Only same-site relative links are allowed; anything else loses href."""

    return EXTERNAL_HREF_RE.sub("", fragment)


def scrub_contacts(fragment: str) -> tuple[str, list[str]]:
    """Replace any paragraph containing contact details with the hand-off notice."""

    hits: list[str] = []

    def replace_paragraph(match: re.Match[str]) -> str:
        text = TAG_RE.sub("", match.group(1))
        matched = [name for name, pattern in CONTACT_PATTERNS if pattern.search(text)]
        if not matched:
            return match.group(0)
        hits.extend(matched)
        return f"<p>{NOTICE}</p>"

    cleaned = PARAGRAPH_RE.sub(replace_paragraph, fragment)

    plain = TAG_RE.sub("", cleaned)
    leftover = [name for name, pattern in CONTACT_PATTERNS if pattern.search(plain)]
    if leftover:
        hits.extend(leftover)
        cleaned = f"<p>{NOTICE}</p>"

    return cleaned, sorted(set(hits))


def sanitize_answer_html(raw: str) -> tuple[str, list[str]]:
    cleaned = bleach.clean(
        raw,
        tags=ALLOWED_TAGS,
        attributes=ALLOWED_ATTRIBUTES,
        protocols=["http", "https"],
        strip=True,
    )
    cleaned = _drop_external_links(cleaned)
    return scrub_contacts(cleaned)


def plain_text(raw: str) -> str:
    """Strip tags and unescape entities; used for summaries and snippets."""

    without_tags = TAG_RE.sub(" ", raw)
    text = html_lib.unescape(without_tags)
    return re.sub(r"\s+", " ", text).strip()


def summarize(raw: str, limit: int = 60) -> str:
    text = plain_text(raw)
    if len(text) <= limit:
        return text
    return text[:limit]
