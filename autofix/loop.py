"""The healing loop: detect → propose → validate → retry with feedback."""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional, Protocol

from .contract import Contract, Report, validate
from .extract import ExtractionError, extract
from .spec import ScraperSpec


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens


@dataclass
class Proposal:
    spec: ScraperSpec
    rationale: str
    usage: Usage = field(default_factory=Usage)


@dataclass
class Attempt:
    spec: ScraperSpec
    rationale: str
    report: Report
    records: list[dict[str, Any]]


@dataclass
class HealContext:
    broken_spec: ScraperSpec
    contract: Contract
    html: str
    reference_html: Optional[str]
    first_report: Report
    previous: list[Attempt]


class HealerError(Exception):
    """A healer could not produce a usable proposal (refusal, malformed output...)."""


class Healer(Protocol):
    name: str

    def propose(self, ctx: HealContext) -> Proposal: ...


@dataclass
class HealResult:
    status: str  # "healthy" (no repair needed) | "healed" | "failed"
    spec: ScraperSpec
    records: list[dict[str, Any]]
    first_report: Report
    attempts: list[Attempt]
    usage: Usage
    seconds: float

    @property
    def ok(self) -> bool:
        return self.status in ("healthy", "healed")


def run_spec(spec: ScraperSpec, contract: Contract, html: str) -> tuple[list[dict[str, Any]], Report]:
    try:
        records = extract(spec, html)
    except ExtractionError as exc:
        return [], Report(errors=[str(exc)], item_count=0)
    return records, validate(contract, records)


def heal(
    spec: ScraperSpec,
    contract: Contract,
    html: str,
    healer: Healer,
    reference_html: Optional[str] = None,
    max_attempts: int = 3,
) -> HealResult:
    start = time.perf_counter()
    records, report = run_spec(spec, contract, html)
    usage = Usage()
    if report.passed:
        return HealResult("healthy", spec, records, report, [], usage, time.perf_counter() - start)

    attempts: list[Attempt] = []
    for _ in range(max_attempts):
        ctx = HealContext(spec, contract, html, reference_html, report, list(attempts))
        try:
            proposal = healer.propose(ctx)
        except HealerError as exc:
            attempts.append(Attempt(spec, f"healer error: {exc}", Report(errors=[f"healer error: {exc}"], item_count=0), []))
            continue
        usage.add(proposal.usage)
        new_records, new_report = run_spec(proposal.spec, contract, html)
        attempts.append(Attempt(proposal.spec, proposal.rationale, new_report, new_records))
        if new_report.passed:
            return HealResult("healed", proposal.spec, new_records, report, attempts, usage, time.perf_counter() - start)
    last = attempts[-1]
    return HealResult("failed", last.spec, last.records, report, attempts, usage, time.perf_counter() - start)
