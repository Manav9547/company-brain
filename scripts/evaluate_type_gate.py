"""Offline comparison of entity-type gate variants. Read-only.

Phase G2.3.1, Phase C. Runs every variant over the human-reviewed
gold set and reports, per row, what each would decide and why.

Nothing is enabled. The production impact policy, the validator, the
graphs and the container are untouched; this only reads gold-v2 and
calls the experimental gate.

Two numbers would be misleading here and are deliberately not
reported as rates: the gold-positive population is 2 rows out of 31,
and two of the five gap rows share a single source sentence. Cases
are listed instead.

    python scripts/evaluate_type_gate.py --write
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from impact_type_gate import ALL_VARIANTS, compose, evaluate_gate  # noqa: E402
from relationship_evidence import build_evidence  # noqa: E402

GOLD = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"
OUT = PROJECT_ROOT / "reports" / "phase-g2-3-type-gate-evaluation.json"

AMBIGUOUS_NAMES = frozenset({
    "Redwood Inference", "Redwood", "Dedicated", "Hosted", "Private"})

# The counter-test named in the task: this must survive every variant
# that is recommended.
MUST_SURVIVE = "pre-upgrade jobs -AFFECTS-> Helm"


def entity_id(name) -> str:
    return (name or "").strip().lower().replace(" ", "_")


def current_eligibility(row) -> bool:
    """Today's decision, from the unchanged validator."""
    record = build_evidence(
        chunk_id=row["gold_id"], chunk_text=row["source_span"],
        document_id=row["document_id"], quote=row["source_span"],
        subject_id=entity_id(row["subject"]), subject_name=row["subject"],
        subject_type=row.get("subject_type") or "",
        object_id=entity_id(row["object"]), object_name=row["object"],
        object_type=row.get("object_type") or "",
        predicate=row["predicate"], ambiguous_names=AMBIGUOUS_NAMES)
    return record.strong_impact_eligible


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    rows = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines()
            if l.strip()]

    unresolved = [r for r in rows
                  if r.get("review_status") not in
                  ("human_confirmed", "human_corrected")]

    results = []
    for row in rows:
        gold_eligible = row["strong_impact_eligible"] == "yes"
        baseline = current_eligibility(row)
        triple = f"{row['subject']} -{row['predicate']}-> {row['object']}"

        per_variant = {}
        for variant in ALL_VARIANTS:
            decision = evaluate_gate(
                variant, row.get("subject_type"), row.get("object_type"))
            final = compose(baseline, decision)
            outcome = ("true_positive" if gold_eligible and final else
                       "false_positive" if final else
                       "false_negative" if gold_eligible else "true_negative")
            per_variant[variant] = {
                **decision.to_dict(),
                "final_eligible": final,
                "outcome": outcome,
            }

        results.append({
            "gold_id": row["gold_id"],
            "triple": triple,
            "origin": row["origin"],
            "category": row["category"],
            "subject_type": row.get("subject_type"),
            "object_type": row.get("object_type"),
            "gold_strong_impact_eligible": row["strong_impact_eligible"],
            "gold_technical_impact_eligible": row["technical_impact_eligible"],
            "gold_source_support": row["source_support"],
            "current_validator_eligible": baseline,
            "variants": per_variant,
            "notes": row["notes"],
        })

    def confusion(variant):
        return dict(Counter(r["variants"][variant]["outcome"]
                            for r in results))

    # The five rows the gate exists to reject.
    gap_rows = [r for r in results
                if r["gold_source_support"] == "supported"
                and r["gold_technical_impact_eligible"] == "no"]

    counter_test = next(
        (r for r in results if r["triple"] == MUST_SURVIVE), None)

    summary = {
        "phase": "G2.3.1",
        "step": "Phase C - offline entity-type gate",
        "evaluated_at": date.today().isoformat(),
        "status": "OFFLINE EXPERIMENT. No variant is enabled in production.",
        "gold_version": rows[0]["gold_version"],
        "gold_rows": len(rows),
        "gold_review_state": {
            "human_reviewed": sum(1 for r in rows if r.get("human_reviewed")),
            "unresolved": len(unresolved),
        },
        "why_no_rates": (
            "Only 2 of 31 gold rows are strong-impact eligible, and the "
            "two 'Restore time' gap rows share one source sentence, so "
            "the five gap rows are four independent observations. "
            "Precision and recall computed on this would mislead. "
            "Per-row decisions are reported instead."),
        "variants": {
            variant: {
                "confusion": confusion(variant),
                "admitted_total": sum(
                    1 for r in results
                    if r["variants"][variant]["final_eligible"]),
                "gap_rows_rejected": sum(
                    1 for r in gap_rows
                    if not r["variants"][variant]["final_eligible"]),
                "gap_rows_total": len(gap_rows),
                "counter_test_survives": (
                    counter_test["variants"][variant]["final_eligible"]
                    if counter_test else None),
            } for variant in ALL_VARIANTS
        },
        "counter_test": {
            "triple": MUST_SURVIVE,
            "requirement": (
                "Reviewer-confirmed as 'a technical causal sequence' and "
                "the only clearly valid technical dependency in the "
                "quote-first arm. A variant that rejects it has failed, "
                "however many false positives it removes."),
            "found": counter_test is not None,
            "gold_eligible": (
                counter_test["gold_strong_impact_eligible"]
                if counter_test else None),
            "current_validator_eligible": (
                counter_test["current_validator_eligible"]
                if counter_test else None),
            "by_variant": {
                v: counter_test["variants"][v] for v in ALL_VARIANTS
            } if counter_test else None,
        },
        "gap_rows": [
            {
                "triple": r["triple"],
                "types": f"{r['subject_type']}/{r['object_type']}",
                "current_admits": r["current_validator_eligible"],
                "by_variant": {
                    v: {"passes": r["variants"][v]["passes"],
                        "final": r["variants"][v]["final_eligible"],
                        "reason": r["variants"][v]["reason"]}
                    for v in ALL_VARIANTS},
            } for r in gap_rows
        ],
        "fail_closed_rows": [
            {"triple": r["triple"],
             "types": f"{r['subject_type']}/{r['object_type']}",
             "reason": r["variants"]["strict_allowlist"]["reason"]}
            for r in results
            if r["variants"]["strict_allowlist"]["reason"].startswith(
                "fail closed")
        ],
        "rows": results,
    }

    printable = {k: v for k, v in summary.items() if k != "rows"}
    print(json.dumps(printable, indent=2)[:4200])

    print("\n=== per-variant summary ===")
    for variant in ALL_VARIANTS:
        stats = summary["variants"][variant]
        print(f"\n{variant}")
        print(f"  admitted overall        : {stats['admitted_total']}")
        print(f"  gap rows rejected       : "
              f"{stats['gap_rows_rejected']}/{stats['gap_rows_total']}")
        print(f"  counter-test survives   : {stats['counter_test_survives']}")
        print(f"  confusion               : {stats['confusion']}")

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
