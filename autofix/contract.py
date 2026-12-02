"""Data contracts: what "correct output" means, without knowing every value.

The contract is what a production pipeline would realistically have: types,
ranges, patterns, item-count bounds, and a few *anchor* records carried over
from the last good run (a coffee that cost ₡4 250 yesterday still exists
today). It is the only signal the healing loop gets.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal, Optional

import yaml
from pydantic import BaseModel


class FieldRule(BaseModel):
    type: Literal["str", "float", "bool"]
    required: bool = True
    min: Optional[float] = None
    max: Optional[float] = None
    pattern: Optional[str] = None
    unique: bool = False
    varies: bool = False  # must not hold the same value on every item


class Contract(BaseModel):
    min_items: int
    max_items: int
    fields: dict[str, FieldRule]
    anchors: list[dict[str, Any]] = []

    @classmethod
    def load(cls, path: str | Path) -> "Contract":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


class Report(BaseModel):
    errors: list[str]
    item_count: int

    @property
    def passed(self) -> bool:
        return not self.errors


def _type_ok(value: Any, kind: str) -> bool:
    if kind == "str":
        return isinstance(value, str)
    if kind == "float":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    return isinstance(value, bool)


def validate(contract: Contract, records: list[dict[str, Any]]) -> Report:
    errors: list[str] = []
    n = len(records)
    if not contract.min_items <= n <= contract.max_items:
        errors.append(f"item count {n} outside expected range [{contract.min_items}, {contract.max_items}]")
    if n == 0:
        return Report(errors=errors, item_count=0)

    for name, rule in contract.fields.items():
        values = [r.get(name) for r in records]
        missing = sum(v is None for v in values)
        if rule.required and missing:
            errors.append(f"field '{name}': empty on {missing}/{n} items")
        present = [v for v in values if v is not None]
        bad_type = [v for v in present if not _type_ok(v, rule.type)]
        if bad_type:
            errors.append(f"field '{name}': expected {rule.type}, got e.g. {bad_type[0]!r}")
            continue
        if rule.min is not None or rule.max is not None:
            out = [v for v in present if (rule.min is not None and v < rule.min) or (rule.max is not None and v > rule.max)]
            if out:
                errors.append(f"field '{name}': {len(out)} values outside [{rule.min}, {rule.max}], e.g. {out[0]!r}")
        if rule.pattern:
            rx = re.compile(rule.pattern)
            off = [v for v in present if not rx.search(str(v))]
            if off:
                errors.append(f"field '{name}': {len(off)} values do not match /{rule.pattern}/, e.g. {off[0]!r}")
        if rule.unique and len(set(map(str, present))) != len(present):
            errors.append(f"field '{name}': values are not unique")
        if rule.varies and n > 1 and len(set(map(str, values))) == 1:
            errors.append(f"field '{name}': same value {values[0]!r} on every item (selector probably wrong)")

    for anchor in contract.anchors:
        if not any(all(r.get(k) == v for k, v in anchor.items()) for r in records):
            key = next(iter(anchor))
            near = next((r for r in records if r.get(key) == anchor[key]), None)
            hint = f"; record with same {key}: {near}" if near else ""
            errors.append(f"anchor record {anchor} not found{hint}")
    return Report(errors=errors, item_count=n)
