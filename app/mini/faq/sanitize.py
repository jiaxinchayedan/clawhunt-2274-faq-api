"""HTML whitelist cleaning plus contact-detail scrubbing.

Order matters: whitelist first (so injected markup cannot smuggle a match past
the text nodes), then scan for contact details. Only the matched fragment is
replaced with the hand-off notice - the rest of the answer is preserved - and
the raw value is never returned nor written to alert_logs.

Every content exit (list summary, search snippet, detail answer) goes through
safe_plain_text / sanitize_answer_html, so a phone number cannot leak from a
secondary endpoint.
"""

from __future__ import annotations

import html as html_lib
import re

import bleach

NOTICE = "请通过转人工联系管家团队"

ALLOWED_TAGS = ["p", "ul", "ol", "li", "strong", "em", "a", "br"]
ALLOWED_ATTRIBUTES = {"a": ["href"]}

CONTACT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "phone",
        re.compile(
            r"(?<!\d)(?:\+?86[\s\-\.]*)?1[3-9]\d(?:[\s\-\.]*\d{4}){2}(?!\d)"
            r"|(?<!\d)(?:＋?８６[\s\-\.]*)?１[３-９][０-９](?:[\s\-\.]*[０-９]{4}){2}(?!\d)"
        ),
    ),
    ("email", re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")),
    (
        "wechat",
        re.compile(r"(?:微信号?|wechat|wxid|wx)\s*[:：]?\s*[A-Za-z0-9_\-]{4,20}", re.IGNORECASE),
    ),
)

TAG_RE = re.compile(r"<[^>]+>")
EXTERNAL_HREF_RE = re.compile(r'\shref="(?!\/)[^"]*"', re.IGNORECASE)
# Defence in depth: any remaining run of 11+ digits is not a legitimate FAQ value.
RESIDUAL_DIGITS_RE = re.compile(r"[0-9０-９]{11,}")


def _drop_external_links(fragment: str) -> str:
    """Only same-site relative links are allowed; anything else loses href."""

    return EXTERNAL_HREF_RE.sub("", fragment)


def scrub_contacts(fragment: str) -> tuple[str, list[str]]:
    """Replace each matched contact fragment with the hand-off notice."""

    hits: list[str] = []
    cleaned = fragment
    for name, pattern in CONTACT_PATTERNS:
        cleaned, replaced = pattern.subn(NOTICE, cleaned)
        if replaced:
            hits.append(name)
    if RESIDUAL_DIGITS_RE.search(cleaned):
        cleaned = RESIDUAL_DIGITS_RE.sub(NOTICE, cleaned)
        hits.append("residual_digits")
    # If any pattern still matches after substitution, mask the whole fragment.
    if any(pattern.search(cleaned) for _, pattern in CONTACT_PATTERNS):
        return NOTICE, sorted(set(hits + ["residual_contact"]))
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
    """Strip tags and unescape entities."""

    without_tags = TAG_RE.sub(" ", raw)
    text = html_lib.unescape(without_tags)
    return re.sub(r"\s+", " ", text).strip()


def safe_plain_text(raw: str) -> str:
    """Plain text for list/search exits; sanitised before it can leave the API."""

    cleaned, _ = sanitize_answer_html(raw)
    return plain_text(cleaned)


def summarize(raw: str, limit: int = 60) -> str:
    text = safe_plain_text(raw)
    if len(text) <= limit:
        return text
    return text[:limit]
