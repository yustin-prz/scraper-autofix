"""Run a ScraperSpec against HTML and return plain records."""
from __future__ import annotations

import re
from typing import Any

from bs4 import BeautifulSoup, Tag
from soupsieve import SelectorSyntaxError

from .spec import FieldSpec, ScraperSpec

_NUMBER = re.compile(r"\d+(?:[.,]\d+)?")


class ExtractionError(Exception):
    """The spec could not be applied at all (e.g. an invalid CSS selector)."""


def _transform(raw: str | None, transform: str) -> Any:
    if raw is None:
        return None
    raw = raw.strip()
    if transform == "text":
        return raw or None
    if transform == "price":
        digits = re.sub(r"[^\d.]", "", raw.replace(",", "."))
        try:
            return float(digits) if digits else None
        except ValueError:
            return None
    if transform == "number":
        m = _NUMBER.search(raw)
        return float(m.group().replace(",", ".")) if m else None
    raise ValueError(f"unknown transform {transform!r}")


def _read(item: Tag, f: FieldSpec) -> Any:
    el = item if not f.selector else item.select_one(f.selector)
    if f.transform == "exists":
        return el is not None
    if el is None:
        return None
    raw = el.get(f.attr) if f.attr else el.get_text(" ", strip=True)
    if isinstance(raw, list):  # multi-valued attributes such as class
        raw = " ".join(raw)
    return _transform(raw, f.transform)


def extract(spec: ScraperSpec, html: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "html.parser")
    try:
        items = soup.select(spec.item_selector)
        return [{name: _read(item, f) for name, f in spec.fields.items()} for item in items]
    except SelectorSyntaxError as exc:
        raise ExtractionError(f"invalid CSS selector: {exc}") from exc
