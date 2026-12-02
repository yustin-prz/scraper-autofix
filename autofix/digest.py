"""Shrink a page to what matters for choosing selectors.

Scripts, styles, images' noise and most attributes are dropped; class, id,
href, data-*, aria-label and role are kept because good selectors use them.
"""
from __future__ import annotations

import re

from bs4 import BeautifulSoup, Comment

from .spec import ScraperSpec

_KEEP_ATTRS = {"class", "id", "href", "role", "aria-label", "title", "itemprop", "disabled", "datetime"}
_DROP_TAGS = ["script", "style", "noscript", "svg", "link", "meta", "head", "iframe"]


def clean_html(html: str, max_chars: int = 20000) -> str:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(_DROP_TAGS):
        tag.decompose()
    for c in soup.find_all(string=lambda s: isinstance(s, Comment)):
        c.extract()
    for tag in soup.find_all(True):
        tag.attrs = {k: v for k, v in tag.attrs.items() if k in _KEEP_ATTRS or k.startswith("data-")}
    text = re.sub(r"\n\s*\n+", "\n", str(soup)).strip()
    if len(text) > max_chars:
        raise ValueError(
            f"cleaned page is {len(text)} chars (limit {max_chars}); raise max_chars or scope the page first"
        )
    return text


def reference_item(spec: ScraperSpec, html: str) -> str | None:
    """HTML of the first item on the last known-good page: shows what one record looked like."""
    soup = BeautifulSoup(html, "html.parser")
    item = soup.select_one(spec.item_selector)
    return str(item) if item else None
