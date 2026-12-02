"""Scraper specs: declarative CSS-selector configs, stored as YAML.

A spec is data, not code. That matters for the healer: the model only ever
proposes selectors, which are validated and run by our own extractor; nothing
the model returns is executed.
"""
from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

import yaml
from pydantic import BaseModel, Field

Transform = Literal["text", "price", "number", "exists"]


class FieldSpec(BaseModel):
    selector: str = Field("", description="CSS selector relative to the item; empty = the item itself")
    attr: Optional[str] = Field(None, description="Read this attribute instead of the element text")
    transform: Transform = "text"


class ScraperSpec(BaseModel):
    name: str
    item_selector: str
    fields: dict[str, FieldSpec]

    @classmethod
    def load(cls, path: str | Path) -> "ScraperSpec":
        return cls.model_validate(yaml.safe_load(Path(path).read_text(encoding="utf-8")))

    def to_yaml(self) -> str:
        data = self.model_dump(exclude_none=True)
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True)

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.to_yaml(), encoding="utf-8")
