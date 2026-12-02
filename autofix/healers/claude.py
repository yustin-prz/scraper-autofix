"""Claude-backed healer.

Claude sees the broken spec, the data contract, what the validator
complained about, one item from the last known-good page and the cleaned new
page. It answers with a new spec as schema-constrained JSON (structured
outputs), which we validate with pydantic and run through our own extractor.
On retries it also sees each failed attempt and its validation errors.

The large, stable part of the prompt (page + spec + contract) sits before a
cache breakpoint, so retries on the same page are mostly cache reads.
"""
from __future__ import annotations

import json
from typing import Any, Optional

import anthropic
import yaml
from pydantic import ValidationError

from ..digest import clean_html, reference_item
from ..loop import HealContext, HealerError, Proposal, Usage
from ..spec import FieldSpec, ScraperSpec

DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM = """You repair broken web-scraper configurations.

A scraper is a declarative spec: `item_selector` is a CSS selector that matches one element per record, and each field has a CSS `selector` evaluated *inside* that item (an empty selector means the item element itself), an optional `attr` to read instead of the element's text, and a `transform`:
- text: the element's text (or the attribute value)
- price: digits from the text, e.g. "₡4 250" -> 4250.0
- number: first number in the text or attribute, e.g. "Calificación: 4.8 de 5" -> 4.8
- exists: true when the selector matches something inside the item, else false

The website changed and the spec no longer produces valid data. Propose a corrected spec for the new page.

How to choose selectors:
- Prefer selectors that will survive the next redesign: semantic structure, data-* attributes, aria attributes and stable class names. Avoid build-hash fragments when a stable alternative exists; when classes are hashed, a prefix match such as [class^="Card_title"] is acceptable.
- The item selector must match only real records. Exclude ads, sponsored cards, headers and placeholders (use :not(...) when they share a class with real items).
- Read the current value, not decoys such as struck-through old prices.
- For booleans, pick a selector that matches only in the positive case (e.g. button:not([disabled]), [data-available="true"]).
- The selector engine is soupsieve (CSS Level 4 subset: :not(), :has(), attribute operators, :nth-child). No XPath, no :contains.

Keep every field name from the original spec. In `attr`, use an empty string to read element text. Explain the change briefly in `rationale` (what broke, what you matched instead)."""

_OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "item_selector": {"type": "string"},
        "fields": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "selector": {"type": "string"},
                    "attr": {"type": "string"},
                    "transform": {"type": "string", "enum": ["text", "price", "number", "exists"]},
                },
                "required": ["name", "selector", "attr", "transform"],
                "additionalProperties": False,
            },
        },
        "rationale": {"type": "string"},
    },
    "required": ["item_selector", "fields", "rationale"],
    "additionalProperties": False,
}


class ClaudeHealer:
    name = "claude"

    def __init__(
        self,
        client: Optional[anthropic.Anthropic] = None,
        model: str = DEFAULT_MODEL,
        effort: str = "medium",
    ) -> None:
        self.client = client or anthropic.Anthropic()
        self.model = model
        self.effort = effort

    # ------------------------------------------------------------ prompt
    def build_messages(self, ctx: HealContext) -> list[dict[str, Any]]:
        spec_yaml = ctx.broken_spec.to_yaml()
        contract_yaml = yaml.safe_dump(ctx.contract.model_dump(exclude_none=True), sort_keys=False, allow_unicode=True)
        ref = reference_item(ctx.broken_spec, ctx.reference_html) if ctx.reference_html else None

        stable = [
            f"<broken_spec>\n{spec_yaml}</broken_spec>",
            f"<data_contract>\n{contract_yaml}</data_contract>",
        ]
        if ref:
            stable.append(f"<last_good_item>\nOne item from the last page where the spec worked:\n{ref}\n</last_good_item>")
        stable.append(f"<new_page>\n{clean_html(ctx.html)}\n</new_page>")

        dynamic = ["<validation_errors>\nRunning the broken spec on the new page:\n"
                   + "\n".join(f"- {e}" for e in ctx.first_report.errors) + "\n</validation_errors>"]
        for i, att in enumerate(ctx.previous, 1):
            sample = json.dumps(att.records[:2], ensure_ascii=False)
            dynamic.append(
                f"<failed_attempt number=\"{i}\">\n{att.spec.to_yaml()}Errors:\n"
                + "\n".join(f"- {e}" for e in att.report.errors)
                + f"\nFirst records it produced: {sample}\n</failed_attempt>"
            )
        dynamic.append("Return the corrected spec.")

        return [{
            "role": "user",
            "content": [
                {"type": "text", "text": "\n\n".join(stable), "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": "\n\n".join(dynamic)},
            ],
        }]

    # ------------------------------------------------------------ call
    def propose(self, ctx: HealContext) -> Proposal:
        response = self.client.beta.messages.create(
            model=self.model,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            thinking={"type": "adaptive"},
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": _OUTPUT_SCHEMA}},
            system=SYSTEM,
            messages=self.build_messages(ctx),
        )
        if response.stop_reason == "refusal":
            raise HealerError(f"model declined: {getattr(response, 'stop_details', None)}")
        if response.stop_reason == "max_tokens":
            raise HealerError("response hit max_tokens before finishing the spec")

        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise HealerError("no text block in response")
        try:
            rationale = json.loads(text)["rationale"]
        except (json.JSONDecodeError, KeyError) as exc:
            raise HealerError(f"unparseable proposal: {exc}") from exc
        return Proposal(spec=self.parse(text, ctx.broken_spec), rationale=rationale, usage=_usage(response))

    @staticmethod
    def parse(text: str, broken: ScraperSpec) -> ScraperSpec:
        data = json.loads(text)
        fields = {f["name"]: FieldSpec(selector=f["selector"], attr=f["attr"] or None, transform=f["transform"])
                  for f in data["fields"]}
        missing = set(broken.fields) - set(fields)
        if missing:
            raise HealerError(f"proposal dropped fields: {sorted(missing)}")
        try:
            return ScraperSpec(name=broken.name, item_selector=data["item_selector"],
                               fields={k: fields[k] for k in broken.fields})
        except ValidationError as exc:
            raise HealerError(f"invalid spec: {exc}") from exc


def _usage(response: Any) -> Usage:
    u = response.usage
    return Usage(
        input_tokens=u.input_tokens or 0,
        output_tokens=u.output_tokens or 0,
        cache_read_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        cache_write_tokens=getattr(u, "cache_creation_input_tokens", 0) or 0,
    )
