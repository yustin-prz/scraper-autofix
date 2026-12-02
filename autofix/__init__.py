"""scraper-autofix: self-healing web scrapers with Claude and data contracts."""
from .contract import Contract, validate
from .extract import extract
from .loop import HealResult, heal
from .spec import FieldSpec, ScraperSpec

__all__ = ["Contract", "FieldSpec", "HealResult", "ScraperSpec", "extract", "heal", "validate"]
