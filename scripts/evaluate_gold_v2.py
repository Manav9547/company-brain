"""Metrics over the aligned gold set. Read-only.

Phase G2.3.1, step B6. Precision is computed over what an extractor
emitted; recall over source-derived relationships it could have found.
Those are different populations and are never pooled.

Counts, not percentages, wherever a denominator is in single figures.

    python scripts/evaluate_gold_v2.py --write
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

from relationship_evidence import build_evidence  # noqa: E402

GOLD = PROJECT_ROOT / "reports" / "phase-g2-3-gold-set-v2.jsonl"
OUT = PROJECT_ROOT / "reports" / "phase-g2-3-aligned-evaluation.json"

AMBIGUOUS_NAMES = frozenset({
    "Redwood Inference", "Redwood", "Dedicated", "Hosted", "Private"})


def entity_id(name) -> str:
    return (name or "").strip().lower().replace(" ", "_")


def _review_state(rows) -> dict:
    """Describe the review state from the rows themselves.

    A hardcoded disclaimer goes stale the moment a review lands, and a
    stale disclaimer is worse than none: it either understates finished
    work or, later, overstates it.
    """
    statuses = Counter(r.get("review_status", "unknown") for r in rows)
    unreviewed = sum(1 for r in rows if not r.get("human_reviewed"))
    unresolved = statuses.get("needs_human_review", 0) + statuses.get(
        "needs_second_review", 0)
    if unreviewed:
        verdict = (f"{unreviewed} of {len(rows)} rows have not been seen by "
                   "a human. Metrics are provisional.")
    elif unresolved:
        verdict = (f"All {len(rows)} rows were human-reviewed, but "
                   f"{unresolved} remain unresolved and are flagged "
                   "needs_second_review. Metrics are human-grounded but "
                   "not final.")
    else:
        verdict = (f"All {len(rows)} rows are human-reviewed and resolved.")
    return {"by_status": dict(statuses),
            "rows_never_seen_by_a_human": unreviewed,
            "unresolved_rows": unresolved,
            "verdict": verdict}


def judge(row) -> dict:
    """Validator output for one gold row. Stored beside, never used to
    decide the gold label."""
    record = build_evidence(
        chunk_id=row["gold_id"], chunk_text=row["source_span"],
        document_id=row["document_id"], quote=row["source_span"],
        subject_id=entity_id(row["subject"]), subject_name=row["subject"],
        subject_type=row.get("subject_type") or "",
        object_id=entity_id(row["object"]), object_name=row["object"],
        object_type=row.get("object_type") or "",
        predicate=row["predicate"], ambiguous_names=AMBIGUOUS_NAMES)
    return {
        "quote_status": record.quote_status,
        "endpoint_binding_status": record.endpoint_binding_status,
        "predicate_support_status": record.predicate_support_status,
        "direction_status": record.direction_status,
        "entity_identity_status": record.entity_identity_status,
        "verification_status": record.verification_status,
        "strong_impact_eligible": record.strong_impact_eligible,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    if not GOLD.exists():
        print(f"missing {GOLD}", file=sys.stderr)
        return 2
    rows = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines()
            if l.strip()]

    scored = []
    for row in rows:
        verdict = judge(row)
        gold_eligible = row["strong_impact_eligible"] == "yes"
        got = verdict["strong_impact_eligible"]
        outcome = ("true_positive" if gold_eligible and got else
                   "false_positive" if got else
                   "false_negative" if gold_eligible else "true_negative")
        scored.append({
            "gold_id": row["gold_id"], "origin": row["origin"],
            "category": row["category"],
            "triple": f"{row['subject']} -{row['predicate']}-> {row['object']}",
            "span": row["source_span"][:150],
            "gold": {k: row[k] for k in (
                "relationship_present", "endpoint_identity_correct",
                "predicate_supported", "direction_correct", "modality",
                "source_support", "technical_impact_eligible",
                "strong_impact_eligible")},
            "validator": verdict,
            "eligibility_outcome": outcome,
            "notes": row["notes"],
        })

    def subset(*origins):
        return [r for r in scored if r["origin"] in origins]

    def confusion(rows_):
        return dict(Counter(r["eligibility_outcome"] for r in rows_))

    extractor_rows = subset("quote_first_occurrence", "sdk_default_edge")
    quote_first = subset("quote_first_occurrence")
    sdk_default = subset("sdk_default_edge")
    source_rows = subset("source_derived")

    # Recall population: source relationships a reviewer judged to be
    # genuine technical dependencies. Only these could have been found.
    recall_population = [
        r for r in source_rows
        if r["gold"]["technical_impact_eligible"] == "yes"]
    recovered = [r for r in recall_population
                 if r["validator"]["strong_impact_eligible"]]

    judgeable_direction = [
        r for r in scored if r["gold"]["direction_correct"] in ("yes", "no")]
    direction_agree = [
        r for r in judgeable_direction
        if (r["gold"]["direction_correct"] == "yes")
        == (r["validator"]["direction_status"] == "as_stated")]

    summary = {
        "phase": "G2.3.1",
        "step": "B6 - aligned metrics",
        "evaluated_at": date.today().isoformat(),
        "gold_version": rows[0]["gold_version"],
        "gold_rows": len(rows),
        "human_confirmed_rows": sum(
            1 for r in rows if r.get("review_status") == "human_confirmed"),
        "rows_awaiting_human_review": sum(
            1 for r in rows if r.get("review_status") == "needs_human_review"),
        "rows_needing_second_review": sum(
            1 for r in rows if r.get("review_status") == "needs_second_review"),
        # Stated from the data rather than hardcoded, so the claim can
        # never drift out of step with the file it describes.
        "review_state": _review_state(rows),
        "populations": {
            "quote_first_occurrences": len(quote_first),
            "sdk_default_edges": len(sdk_default),
            "source_derived_sentences": len(source_rows),
            "migrated_v1_rows": len(subset("gold_v1_migrated")),
            "note": (
                "Occurrences, merged edges and source sentences are three "
                "different units. They are reported separately and never "
                "pooled into one denominator."),
        },
        "strong_impact": {
            "all_rows": confusion(scored),
            "quote_first_only": confusion(quote_first),
            "sdk_default_only": confusion(sdk_default),
            "gold_eligible_total": sum(
                1 for r in scored
                if r["gold"]["strong_impact_eligible"] == "yes"),
            "false_admissions": sum(
                1 for r in scored
                if r["eligibility_outcome"] == "false_positive"),
        },
        "recall_source_derived_technical_dependencies": {
            "population": len(recall_population),
            "recovered_as_strong_impact": len(recovered),
            "definition": (
                "Of source sentences a reviewer judged to express a real "
                "technical dependency, how many the validator would admit. "
                "A tiny population; reported as a count, not a rate."),
            "cases": [
                {"triple": r["triple"], "span": r["span"][:110],
                 "recovered": r["validator"]["strong_impact_eligible"],
                 "why": r["notes"][:150]}
                for r in recall_population],
        },
        "source_sentences_correctly_skipped": {
            "total_source_rows": len(source_rows),
            "gold_says_not_a_technical_dependency": sum(
                1 for r in source_rows
                if r["gold"]["technical_impact_eligible"] == "no"),
            "interpretation": (
                "A dependency cue in the source is not a missed "
                "relationship. Most uncaptured sentences are negated, "
                "conditional, pronoun-subjected or non-technical, and "
                "skipping them is correct behaviour."),
        },
        "dimensions": {
            "quote_exactness": {
                "valid": sum(1 for r in scored
                             if r["validator"]["quote_status"] == "valid"),
                "of": len(scored),
                "note": "Every gold span is by construction verbatim.",
            },
            "endpoint_binding_both": {
                "both": sum(
                    1 for r in scored
                    if r["validator"]["endpoint_binding_status"]
                    == "both_in_sentence"),
                "of": len(scored),
            },
            "predicate_support_agreement": {
                "gold_unsupported_and_validator_agrees": sum(
                    1 for r in scored
                    if r["gold"]["predicate_supported"] == "no"
                    and r["validator"]["predicate_support_status"] != "supported"),
                "gold_unsupported_total": sum(
                    1 for r in scored
                    if r["gold"]["predicate_supported"] == "no"),
                "gold_supported_and_validator_agrees": sum(
                    1 for r in scored
                    if r["gold"]["predicate_supported"] == "yes"
                    and r["validator"]["predicate_support_status"] == "supported"),
                "gold_supported_total": sum(
                    1 for r in scored
                    if r["gold"]["predicate_supported"] == "yes"),
            },
            "direction_accuracy_among_judgeable": {
                "agree": len(direction_agree),
                "of": len(judgeable_direction),
            },
            "identity_ambiguity": {
                "gold_ambiguous": sum(
                    1 for r in scored
                    if r["gold"]["endpoint_identity_correct"] == "ambiguous"),
                "validator_ambiguous": sum(
                    1 for r in scored
                    if r["validator"]["entity_identity_status"]
                    == "ambiguous_type"),
            },
        },
        "unresolved_labels": {
            "source_support_ambiguous_or_insufficient": sum(
                1 for r in scored if r["gold"]["source_support"]
                in ("ambiguous", "not_enough_context")),
            "any_dimension_unclear": sum(
                1 for r in scored
                if "unclear" in (r["gold"]["relationship_present"],
                                 r["gold"]["direction_correct"],
                                 r["gold"]["predicate_supported"],
                                 r["gold"]["modality"])),
        },
        "technical_vs_linguistic_gap": {
            "definition": (
                "Rows where the source genuinely asserts the relation but "
                "a reviewer judged it unfit for technical change "
                "propagation. This is the population the Phase C type "
                "gate would target."),
            "count": sum(
                1 for r in scored
                if r["gold"]["source_support"] == "supported"
                and r["gold"]["technical_impact_eligible"] == "no"),
            "cases": [
                {"triple": r["triple"], "category": r["category"],
                 "validator_admits": r["validator"]["strong_impact_eligible"]}
                for r in scored
                if r["gold"]["source_support"] == "supported"
                and r["gold"]["technical_impact_eligible"] == "no"],
        },
        "disagreements": [
            r for r in scored
            if r["eligibility_outcome"] in ("false_positive", "false_negative")],
        "rows": scored,
    }

    printable = {k: v for k, v in summary.items()
                 if k not in ("rows", "disagreements")}
    print(json.dumps(printable, indent=2))
    print(f"\n--- {len(summary['disagreements'])} eligibility disagreements ---")
    for row in summary["disagreements"]:
        print(f"\n[{row['eligibility_outcome']}] {row['triple']}")
        print(f"  origin   : {row['origin']} / {row['category']}")
        print(f"  gold     : support={row['gold']['source_support']} "
              f"technical={row['gold']['technical_impact_eligible']}")
        print(f"  validator: {row['validator']['verification_status']} "
              f"eligible={row['validator']['strong_impact_eligible']}")
        print(f"  why      : {row['notes'][:160]}")

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
