"""ClaudeHealer request/response handling, tested offline with a stub client."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from autofix import Contract, ScraperSpec
from autofix.healers.claude import ClaudeHealer
from autofix.loop import Attempt, HealContext, HealerError
from autofix.contract import Report

ROOT = Path(__file__).resolve().parent.parent


class StubMessages:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return self.response


def stub_client(text=None, stop_reason="end_turn"):
    content = [SimpleNamespace(type="thinking", thinking="")]
    if text is not None:
        content.append(SimpleNamespace(type="text", text=text))
    usage = SimpleNamespace(input_tokens=1200, output_tokens=300, cache_read_input_tokens=0, cache_creation_input_tokens=5000)
    msgs = StubMessages(SimpleNamespace(content=content, stop_reason=stop_reason, stop_details=None, usage=usage))
    return SimpleNamespace(beta=SimpleNamespace(messages=msgs)), msgs


def proposal_json(**overrides):
    data = {
        "item_selector": "article[class^='Card_root']",
        "fields": [
            {"name": "name", "selector": "h2", "attr": "", "transform": "text"},
            {"name": "price", "selector": "[class^='Card_price']", "attr": "", "transform": "price"},
            {"name": "rating", "selector": "[aria-label]", "attr": "aria-label", "transform": "number"},
            {"name": "url", "selector": "a[href]", "attr": "href", "transform": "text"},
            {"name": "in_stock", "selector": "[class^='Badge_ok']", "attr": "", "transform": "exists"},
        ],
        "rationale": "classes are hashed; matched on stable prefixes",
    }
    data.update(overrides)
    return json.dumps(data)


@pytest.fixture
def ctx():
    spec = ScraperSpec.load(ROOT / "specs/catalog.yaml")
    contract = Contract.load(ROOT / "specs/catalog.contract.yaml")
    html = (ROOT / "fixtures/hashed_classes.html").read_text(encoding="utf-8")
    ref = (ROOT / "fixtures/v1_baseline.html").read_text(encoding="utf-8")
    report = Report(errors=["item count 0 outside expected range [5, 60]"], item_count=0)
    return HealContext(spec, contract, html, ref, report, [])


def test_request_shape(ctx):
    client, msgs = stub_client(proposal_json())
    ClaudeHealer(client=client).propose(ctx)
    call = msgs.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["thinking"] == {"type": "adaptive"}
    assert call["fallbacks"] == "default"
    assert call["output_config"]["format"]["type"] == "json_schema"
    stable, dynamic = call["messages"][0]["content"]
    assert stable["cache_control"] == {"type": "ephemeral"}
    assert "<new_page>" in stable["text"] and "<last_good_item>" in stable["text"]
    assert "<validation_errors>" in dynamic["text"]


def test_parses_proposal_and_usage(ctx):
    client, _ = stub_client(proposal_json())
    proposal = ClaudeHealer(client=client).propose(ctx)
    assert proposal.spec.fields["url"].attr == "href"
    assert proposal.spec.fields["name"].attr is None  # "" means element text
    assert proposal.usage.cache_write_tokens == 5000
    assert "hashed" in proposal.rationale


def test_failed_attempts_are_fed_back(ctx):
    bad = ctx.broken_spec
    ctx.previous.append(Attempt(bad, "first try", Report(errors=["field 'price': empty on 8/8 items"], item_count=8), []))
    client, msgs = stub_client(proposal_json())
    ClaudeHealer(client=client).propose(ctx)
    dynamic = msgs.calls[0]["messages"][0]["content"][1]["text"]
    assert '<failed_attempt number="1">' in dynamic and "empty on 8/8" in dynamic


def test_dropped_field_is_rejected(ctx):
    data = json.loads(proposal_json())
    data["fields"] = data["fields"][:-1]
    client, _ = stub_client(json.dumps(data))
    with pytest.raises(HealerError, match="dropped fields"):
        ClaudeHealer(client=client).propose(ctx)


def test_refusal_becomes_healer_error(ctx):
    client, _ = stub_client(None, stop_reason="refusal")
    with pytest.raises(HealerError, match="declined"):
        ClaudeHealer(client=client).propose(ctx)
