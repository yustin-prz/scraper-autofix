"""CLI: heal one page.

    python -m autofix --page fixtures/hashed_classes.html --healer claude
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

from .contract import Contract
from .healers import get_healer
from .loop import heal
from .spec import ScraperSpec


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(prog="autofix", description="Repair a broken scraper spec against a changed page.")
    ap.add_argument("--spec", default="specs/catalog.yaml")
    ap.add_argument("--contract", default="specs/catalog.contract.yaml")
    ap.add_argument("--page", required=True, help="HTML of the changed page")
    ap.add_argument("--reference", default="fixtures/v1_baseline.html", help="last known-good HTML (optional)")
    ap.add_argument("--healer", choices=["heuristic", "claude"], default="claude")
    ap.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    ap.add_argument("--max-attempts", type=int, default=3)
    ap.add_argument("--write", help="save the repaired spec to this path")
    args = ap.parse_args()

    spec = ScraperSpec.load(args.spec)
    contract = Contract.load(args.contract)
    html = Path(args.page).read_text(encoding="utf-8")
    reference = Path(args.reference).read_text(encoding="utf-8") if args.reference and Path(args.reference).exists() else None
    healer = get_healer(args.healer, **({"effort": args.effort} if args.healer == "claude" else {}))

    result = heal(spec, contract, html, healer, reference_html=reference, max_attempts=args.max_attempts)

    if result.status == "healthy":
        print("Spec still valid on this page; nothing to repair.")
        return 0
    print("Broken spec — validation errors:")
    for e in result.first_report.errors:
        print(f"  - {e}")
    for i, att in enumerate(result.attempts, 1):
        verdict = "passed" if att.report.passed else "rejected"
        print(f"\nAttempt {i} ({verdict}): {att.rationale}")
        for e in att.report.errors:
            print(f"  - {e}")

    print("\nSpec diff:")
    diff = difflib.unified_diff(spec.to_yaml().splitlines(), result.spec.to_yaml().splitlines(),
                                "before.yaml", "after.yaml", lineterm="")
    print("\n".join(diff))
    if result.ok:
        print(f"\nFirst records:\n{json.dumps(result.records[:2], ensure_ascii=False, indent=2)}")
    u = result.usage
    if u.input_tokens or u.output_tokens:
        print(f"\nTokens: {u.input_tokens} in, {u.output_tokens} out, "
              f"{u.cache_read_tokens} cache read, {u.cache_write_tokens} cache write · {result.seconds:.1f}s")
    if result.ok and args.write:
        result.spec.save(args.write)
        print(f"Saved repaired spec to {args.write}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
