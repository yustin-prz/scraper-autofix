from pathlib import Path

import pytest

from autofix import Contract, ScraperSpec, extract, validate
from autofix.digest import clean_html
from autofix.loop import HealerError, Proposal, heal, run_spec
from autofix.healers import HeuristicHealer
from bench.sites import PRODUCTS, SCENARIOS, next_deploy

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def spec():
    return ScraperSpec.load(ROOT / "specs/catalog.yaml")


@pytest.fixture(scope="module")
def contract():
    return Contract.load(ROOT / "specs/catalog.contract.yaml")


def page(key: str) -> str:
    return (ROOT / f"fixtures/{key}.html").read_text(encoding="utf-8")


def test_baseline_spec_reads_ground_truth(spec, contract):
    records, report = run_spec(spec, contract, page("v1_baseline"))
    assert report.passed, report.errors
    assert records == PRODUCTS


@pytest.mark.parametrize("scenario", [s.key for s in SCENARIOS])
def test_every_scenario_breaks_the_baseline_and_is_detected(spec, contract, scenario):
    records, report = run_spec(spec, contract, page(scenario))
    assert not report.passed, "scenario should break the original spec"
    assert records != PRODUCTS


def test_fixtures_are_up_to_date():
    for s in SCENARIOS:
        assert page(s.key) == s.render(), f"fixtures/{s.key}.html is stale: run python -m bench.sites"


def test_contract_catches_decoy_price_through_anchor(contract):
    wrong = [dict(p) for p in PRODUCTS]
    wrong[0]["price"] = 4887.0  # the struck-through "before" price
    report = validate(contract, wrong)
    assert any("anchor" in e for e in report.errors)


def test_contract_flags_constant_boolean(contract):
    flat = [dict(p, in_stock=False) for p in PRODUCTS]
    assert any("same value" in e for e in validate(contract, flat).errors)


def test_invalid_selector_is_reported_not_raised(spec, contract):
    broken = spec.model_copy(update={"item_selector": "div[[["})
    records, report = run_spec(broken, contract, page("v1_baseline"))
    assert records == [] and "invalid CSS selector" in report.errors[0]


def test_clean_html_drops_noise_keeps_selector_hooks():
    out = clean_html(page("test_ids_only"))
    assert "<script" not in out and "analytics.js" not in out
    assert 'data-testid="product-price"' in out


def test_next_deploy_changes_only_volatile_classes():
    html = page("full_redesign")
    assert next_deploy(html) == html  # BEM names are stable
    assert next_deploy(page("hashed_classes")) != page("hashed_classes")


class ScriptedHealer:
    """Test double that returns pre-written specs in order."""
    name = "scripted"

    def __init__(self, specs):
        self.specs = list(specs)
        self.seen_previous = []

    def propose(self, ctx):
        self.seen_previous.append(len(ctx.previous))
        nxt = self.specs.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return Proposal(spec=nxt, rationale="scripted")


def test_loop_retries_with_feedback_until_contract_passes(spec, contract):
    wrong = spec.model_copy(update={"item_selector": "div.nope"})
    right = ScraperSpec.load(ROOT / "specs/catalog.yaml").model_copy(update={"item_selector": "div.item-tile"})
    right.fields["name"].selector = "h2.item-name a"
    right.fields["url"].selector = "h2.item-name a"
    right.fields["price"].selector = "span.item-price"
    right.fields["rating"].selector = "span.item-score"
    right.fields["in_stock"].selector = "span.availability.available"
    healer = ScriptedHealer([HealerError("malformed"), wrong, right])

    result = heal(spec, contract, page("class_rename"), healer, max_attempts=3)

    assert result.status == "healed"
    assert result.records == PRODUCTS
    assert len(result.attempts) == 3
    assert healer.seen_previous == [0, 1, 2]  # each retry sees every earlier failure


def test_loop_gives_up_after_max_attempts(spec, contract):
    bad = spec.model_copy(update={"item_selector": "div.nope"})
    result = heal(spec, contract, page("class_rename"), ScriptedHealer([bad, bad]), max_attempts=2)
    assert result.status == "failed" and len(result.attempts) == 2


def test_healthy_page_skips_the_healer(spec, contract):
    result = heal(spec, contract, page("v1_baseline"), ScriptedHealer([]))
    assert result.status == "healthy" and not result.attempts


def test_heuristic_baseline_never_accepts_wrong_data(spec, contract):
    """Safety property: whatever it cannot fix, it must not silently get wrong."""
    for s in SCENARIOS:
        result = heal(spec, contract, page(s.key), HeuristicHealer(), reference_html=page("v1_baseline"))
        if result.ok:
            assert result.records == PRODUCTS, s.key
