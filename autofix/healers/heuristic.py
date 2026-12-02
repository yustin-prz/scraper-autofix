"""Rule-based baseline healer (no LLM).

This is roughly what a careful engineer would script without an LLM:
1. Find the item container again by locating anchor values (yesterday's
   product name and price) and taking their lowest common ancestor.
2. For each field, keep the old selector if it still reads a valid value;
   otherwise try every element/attribute inside an anchor item and pick the
   one whose value matches the anchor (or is the right type), preferring
   selectors that look like the old one.

It exists to give the benchmark an honest point of comparison.
"""
from __future__ import annotations

import difflib
from typing import Any, Iterable, Optional

from bs4 import BeautifulSoup, Tag
from soupsieve import SelectorSyntaxError

from ..contract import Contract, FieldRule
from ..extract import _read
from ..loop import HealContext, HealerError, Proposal
from ..spec import FieldSpec, ScraperSpec


def _css_ident(name: str) -> bool:
    return bool(name) and (name[0].isalpha() or name[0] in "_-") and all(c.isalnum() or c in "_-" for c in name)


def _simple_selector(el: Tag) -> str:
    classes = [c for c in el.get("class", []) if _css_ident(c)]
    return el.name + "".join(f".{c}" for c in classes)


def _safe_select(root: Tag, selector: str) -> list[Tag]:
    try:
        return root.select(selector)
    except SelectorSyntaxError:
        return []


def _own_text(el: Tag) -> str:
    return el.get_text(" ", strip=True)


def _value_ok(value: Any, rule: Optional[FieldRule]) -> bool:
    if value is None or rule is None:
        return value is not None
    if rule.type == "float":
        return isinstance(value, float) and (rule.min is None or value >= rule.min) and (rule.max is None or value <= rule.max)
    if rule.type == "str":
        return isinstance(value, str) and bool(value)
    return isinstance(value, bool)


class HeuristicHealer:
    name = "heuristic"

    def propose(self, ctx: HealContext) -> Proposal:
        soup = BeautifulSoup(ctx.html, "html.parser")
        spec, contract = ctx.broken_spec, ctx.contract
        anchors = [a for a in contract.anchors if "name" in a]
        if not anchors:
            raise HealerError("heuristic healer needs anchor records with a 'name'")

        item_selector = self._item_selector(soup, spec, contract, anchors)
        items = _safe_select(soup, item_selector)
        anchor_items = self._anchor_items(items, anchors)
        if not anchor_items:
            raise HealerError("could not locate anchor records on the new page")

        fields: dict[str, FieldSpec] = {}
        for name, old in spec.fields.items():
            fields[name] = self._field(name, old, contract.fields.get(name), items, anchor_items)
        new = ScraperSpec(name=spec.name, item_selector=item_selector, fields=fields)
        return Proposal(spec=new, rationale="heuristic: anchor-based container + similarity-ranked field selectors")

    # ---------------------------------------------------------------- items
    def _item_selector(self, soup: BeautifulSoup, spec: ScraperSpec, contract: Contract, anchors: list[dict]) -> str:
        old = _safe_select(soup, spec.item_selector)
        if contract.min_items <= len(old) <= contract.max_items and self._anchor_items(old, anchors):
            return spec.item_selector
        containers = []
        for a in anchors:
            name_el = self._find_text(soup, a["name"])
            price_el = self._find_number(soup, a.get("price")) if "price" in a else None
            if name_el is None:
                continue
            containers.append(self._lca(name_el, price_el) if price_el is not None else name_el.parent)
        if not containers:
            raise HealerError("anchor names not found on the new page")
        candidates = [_simple_selector(c) for c in containers]
        ranked = sorted(set(candidates), key=lambda s: -candidates.count(s))
        for sel in ranked:
            if contract.min_items <= len(_safe_select(soup, sel)) <= contract.max_items:
                return sel
        return ranked[0]

    @staticmethod
    def _anchor_items(items: Iterable[Tag], anchors: list[dict]) -> list[tuple[Tag, dict]]:
        found = []
        for a in anchors:
            for it in items:
                if a["name"] in _own_text(it):
                    found.append((it, a))
                    break
        return found

    @staticmethod
    def _find_text(soup: BeautifulSoup, text: str) -> Optional[Tag]:
        matches = [el for el in soup.find_all(True) if _own_text(el) == text]
        return min(matches, key=lambda el: len(list(el.descendants))) if matches else None

    @staticmethod
    def _find_number(soup: BeautifulSoup, value: float) -> Optional[Tag]:
        target = str(int(value))
        matches = [el for el in soup.find_all(True)
                   if "".join(ch for ch in _own_text(el) if ch.isdigit()) == target]
        return min(matches, key=lambda el: len(list(el.descendants))) if matches else None

    @staticmethod
    def _lca(a: Tag, b: Tag) -> Tag:
        ancestors = {id(p) for p in [a, *a.parents]}
        for p in [b, *b.parents]:
            if id(p) in ancestors:
                return p
        return a.parent

    # ---------------------------------------------------------------- fields
    def _candidates(self, item: Tag) -> list[FieldSpec]:
        out = [FieldSpec(selector="", attr=k) for k in item.attrs if k.startswith("data-")]
        for el in [item, *item.find_all(True)]:
            sel = "" if el is item else _simple_selector(el)
            out.append(FieldSpec(selector=sel))
            for k in el.attrs:
                if k in ("href", "aria-label", "title") or k.startswith("data-"):
                    out.append(FieldSpec(selector=sel, attr=k))
        return out

    def _field(self, name: str, old: FieldSpec, rule: Optional[FieldRule],
               items: list[Tag], anchor_items: list[tuple[Tag, dict]]) -> FieldSpec:
        def fits(f: FieldSpec) -> bool:
            for it, a in anchor_items:
                v = _read(it, f)
                if name in a and v != a[name]:
                    return False
                if name not in a and not _value_ok(v, rule):
                    return False
            values = [_read(it, f) for it in items]
            if rule is not None and rule.required and not all(_value_ok(v, rule) for v in values):
                return False
            if rule is not None and rule.varies and len(set(map(str, values))) < 2:
                return False
            return True

        if fits(old):
            return old

        if old.transform == "exists":
            return self._exists_field(old, rule, items, anchor_items, name)

        pool = [FieldSpec(selector=c.selector, attr=c.attr, transform=old.transform)
                for c in self._candidates(anchor_items[0][0])]
        good = [c for c in pool if fits(c)]
        if not good:
            return old
        target = f"{old.selector}|{old.attr or ''}"
        return max(good, key=lambda c: difflib.SequenceMatcher(None, target, f"{c.selector}|{c.attr or ''}").ratio())

    def _exists_field(self, old: FieldSpec, rule: Optional[FieldRule], items: list[Tag],
                      anchor_items: list[tuple[Tag, dict]], name: str) -> FieldSpec:
        selectors = set()
        for it in items:
            for el in it.find_all(True):
                selectors.add(_simple_selector(el))
                for k, v in el.attrs.items():
                    if k.startswith("data-") and isinstance(v, str):
                        selectors.add(f'{el.name}[{k}="{v}"]')
        good = []
        for sel in selectors:
            f = FieldSpec(selector=sel, transform="exists")
            values = [_read(it, f) for it in items]
            if len(set(values)) < 2:
                continue
            if any(name in a and _read(it, f) != a[name] for it, a in anchor_items):
                continue
            good.append(f)
        if not good:
            return old
        return max(good, key=lambda c: difflib.SequenceMatcher(None, old.selector, c.selector).ratio())
