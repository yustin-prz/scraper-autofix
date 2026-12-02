# scraper-autofix

**Self-healing web scrapers.** When a site redesign breaks a scraper, a data contract detects it, Claude proposes new selectors, and the loop only accepts a repair whose output passes the contract. The repair is a YAML diff to review, not code to trust.

I maintained 10–12 production scrapers a month at Equifax, and most failures were the same story: the site changed, the selectors silently returned nothing or the wrong thing, and someone fixed them by hand. This project automates that fix and, more importantly, *measures* whether automating it is safe.

```mermaid
flowchart LR
    A[Changed page] --> B[Run spec]
    B --> C{Data contract<br/>passes?}
    C -- yes --> D[Healthy: keep spec]
    C -- no --> E[Claude proposes<br/>new selectors]
    E --> F[Run proposed spec]
    F --> G{Contract<br/>passes?}
    G -- yes --> H[Healed: spec diff<br/>for review]
    G -- "no (retry with errors)" --> E
    G -- "no, attempts exhausted" --> I[Failed: alert a human]
```

## What makes it more than "ask an LLM for a selector"

- **A data contract, not a vibe check.** Types, ranges, patterns, uniqueness, "this boolean can't be the same on every item", plus *anchor records* from the last good run (yesterday's coffee at ₡4 250 should still exist). The contract catches the dangerous failures: a selector that reads the struck-through old price passes every type check, but fails the anchor.
- **The model never runs code.** Claude only returns a spec (CSS selectors + transforms) through schema-constrained structured output. Our extractor runs it, and the contract decides.
- **Retries with feedback.** Each retry includes the previous attempts and exactly which contract rules they broke.
- **An honest benchmark.** 12 realistic breakages, graded against ground truth the healer never sees, compared with a rule-based baseline, and scored on a metric most demos skip: **does the repair survive the next deploy?** (build hashes regenerated, utility classes drifted).
- **Cheap retries.** The page, spec and contract sit before a prompt-cache breakpoint, so retries on the same page are mostly cache reads.

## The 12 breakages

| Scenario | Difficulty | What changed |
|---|---|---|
| `class_rename` | easy | Every class renamed by a design-system migration |
| `wrapper_added` | easy | New wrapper divs and title tag changed h2 → h3 |
| `rating_to_aria` | medium | Rating number replaced by stars; value only in `aria-label` |
| `link_to_data_attr` | medium | Title link removed; URL moved to a `data-href` on the card |
| `price_split` | medium | Price split into spans, plus a decoy struck-through old price |
| `stock_as_button` | medium | Stock badge replaced by an enabled/disabled cart button |
| `sponsored_decoys` | medium | Sponsored ad cards with the same class injected in the list |
| `test_ids_only` | medium | Utility-CSS rewrite; only `data-testid` attributes are stable |
| `cards_to_table` | hard | Card grid rebuilt as a table |
| `list_markup` | hard | Semantic `<ul>/<dl>` markup with new BEM names |
| `hashed_classes` | hard | CSS-module hashed classes; rating only in `aria-label` |
| `full_redesign` | hard | New nesting, names and rating widget |

All scenarios render the same 8 products from [`bench/sites.py`](bench/sites.py), so grading is exact. Every scenario breaks the original spec, and the contract detects every one (see `tests/`).

## Results

Each scenario ends in one of three outcomes:

- **Correct:** the repair passed the contract and every value matches the ground truth.
- **Silent wrong:** the repair passed the contract but some value is wrong. This is the outcome that matters most.
- **Failed:** no repair passed the contract within 3 attempts.

| Healer | Correct | Correct *and* survives next deploy | Silent wrong | Failed |
|---|---|---|---|---|
| Rule-based baseline (no LLM) | 10/12 | 8/12 | 0 | 2 |
| Claude (`claude-opus-5-5`, effort medium) | **12/12** | **12/12** | 0 | 0 |

Claude repaired all 12 scenarios on the first attempt, and every repair survived the next deploy. The full run took about 4 seconds per scenario and cost **$0.28 in total** (≈ $0.02 per repair). It handled exactly the cases the baseline can't: it read the disabled cart button as "sold out", excluded the sponsored cards with `:not(.sponsored)`, and chose stable hooks (`data-testid`, class prefixes like `[class^="Card_root"]`) instead of build hashes.

The baseline is strong on structural changes because the anchors tell it where the data is. It fails where the page has to be *understood*: a disabled button meaning "sold out", or ad cards that share the product class. Its repairs also latch onto build-hash and utility classes, which break on the next deploy. [`results/RESULTS.md`](results/RESULTS.md) has the per-scenario table, and `results/specs/<healer>/` has every repaired spec.

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

pytest -q                                   # offline: 28 tests, no API key
python -m bench.run --healer heuristic      # offline baseline benchmark

export ANTHROPIC_API_KEY=...                # Windows: $env:ANTHROPIC_API_KEY="..."
python -m autofix --page fixtures/hashed_classes.html     # heal one page, print the diff
python -m bench.run --healer claude                       # full benchmark (~12 calls + retries)
```

`python -m autofix` prints the validation errors, each attempt's rationale, the spec diff and the first records. Add `--write repaired.yaml` to save the spec.

## Layout

```
autofix/
  spec.py         ScraperSpec: declarative selectors, YAML
  extract.py      runs a spec on HTML (BeautifulSoup + soupsieve)
  contract.py     data contract + validator (types, ranges, anchors, ...)
  digest.py       strips the page to what matters for selectors
  loop.py         detect → propose → validate → retry
  healers/
    claude.py     Claude healer: structured output, prompt caching, refusal fallback
    heuristic.py  rule-based baseline
bench/
  sites.py        fixture generator: baseline + 12 breakages + "next deploy"
  run.py          benchmark + results/RESULTS.md
specs/            the scraper spec and its data contract
tests/            offline tests (Claude healer tested with a stub client)
```

## Design notes

- **Why CSS specs instead of generated Python?** A spec is data. It can be diffed, reviewed and validated, and a bad proposal can't do anything but extract the wrong fields, which the contract then rejects.
- **Why anchors?** Type checks can't tell the current price from the old price. Two records carried over from the last good run can.
- **Fixtures, not live sites.** The benchmark has to be reproducible and must not hammer real websites. The fixtures model breakages I saw in production: renamed classes, CSS modules, ad injection, and data moving into attributes.
