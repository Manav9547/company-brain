"""Score the validator against the frozen gold set. Read-only.

Phase G2.3. The gold labels were made by reading source text without
consulting the validator, so this comparison measures calibration
rather than self-consistency.

Reports raw counts with explicit numerators and denominators. With 17
rows, percentages would overstate what the sample can support, so
disagreements are listed individually instead.

    python scripts/evaluate_against_gold.py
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

GOLD = PROJECT_ROOT / "reports" / "phase-g2-gold-set.jsonl"
CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
OUT = PROJECT_ROOT / "reports" / "phase-g2-gold-evaluation.json"

AMBIGUOUS_NAMES = frozenset({
    "Redwood Inference", "Redwood", "Dedicated", "Hosted", "Private"})


def load_corpus() -> dict[str, dict]:
    return {
        json.loads(p.read_text(encoding="utf-8"))["doc_id"]:
            json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(CACHE.glob("*/*.json"))
    }


def entity_id(name: str) -> str:
    return name.strip().lower().replace(" ", "_")


def validator_eligible(record) -> bool:
    return bool(record.strong_impact_eligible)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    if not GOLD.exists():
        print(f"missing {GOLD}; run build_gold_set.py first", file=sys.stderr)
        return 2
    corpus = load_corpus()
    rows = [json.loads(l) for l in GOLD.read_text(encoding="utf-8").splitlines()
            if l.strip()]

    results, disagreements = [], []
    confusion = Counter()

    for gold in rows:
        document = corpus[gold["document_id"]]
        # The validator sees the span as its chunk: the gold label is a
        # judgement about that span, so scoring it against a wider
        # window would measure something else.
        record = build_evidence(
            chunk_id=gold["gold_id"], chunk_text=gold["source_span"],
            document_id=gold["document_id"], quote=gold["source_span"],
            subject_id=entity_id(gold["subject"]),
            subject_name=gold["subject"],
            object_id=entity_id(gold["object"]),
            object_name=gold["object"],
            predicate=gold["predicate"],
            ambiguous_names=AMBIGUOUS_NAMES)

        gold_eligible = gold["strong_impact_eligible"] == "yes"
        got_eligible = validator_eligible(record)

        if gold_eligible and got_eligible:
            outcome = "true_positive"
        elif not gold_eligible and not got_eligible:
            outcome = "true_negative"
        elif got_eligible and not gold_eligible:
            outcome = "false_positive"
        else:
            outcome = "false_negative"
        confusion[outcome] += 1

        row = {
            "gold_id": gold["gold_id"],
            "category": gold["category"],
            "triple": f"{gold['subject']} -{gold['predicate']}-> {gold['object']}",
            "source_span": gold["source_span"][:160],
            "gold": {
                "relationship_present": gold["relationship_present"],
                "endpoint_identity_correct": gold["endpoint_identity_correct"],
                "predicate_supported": gold["predicate_supported"],
                "direction_correct": gold["direction_correct"],
                "modality": gold["modality"],
                "source_support": gold["source_support"],
                "strong_impact_eligible": gold["strong_impact_eligible"],
            },
            "validator": {
                "quote_status": record.quote_status,
                "endpoint_binding_status": record.endpoint_binding_status,
                "predicate_support_status": record.predicate_support_status,
                "direction_status": record.direction_status,
                "entity_identity_status": record.entity_identity_status,
                "verification_status": record.verification_status,
                "strong_impact_eligible": got_eligible,
            },
            "eligibility_outcome": outcome,
            "gold_notes": gold["notes"],
        }
        results.append(row)
        if outcome in ("false_positive", "false_negative"):
            disagreements.append(row)

    # Per-dimension agreement, where the two vocabularies map cleanly.
    def agree(gold_value, ok_values) -> bool:
        return gold_value in ok_values

    dimension = Counter()
    for row in results:
        g, v = row["gold"], row["validator"]
        # Modality is only assessed once both endpoints are bound and a
        # cue is found. Counting rows rejected earlier would understate
        # the validator: those are correctly ineligible, just for a
        # different reason. They are tracked separately.
        reached_modality = (
            v["endpoint_binding_status"] == "both_in_sentence")
        if g["modality"] == "negated":
            dimension["modality_negated_total"] += 1
            if not reached_modality:
                dimension["modality_negated_rejected_earlier"] += 1
            elif v["predicate_support_status"] == "negated":
                dimension["modality_negated_caught"] += 1
        if g["modality"] in ("hypothetical", "conditional", "planned"):
            dimension["modality_uncertain_total"] += 1
            if not reached_modality:
                dimension["modality_uncertain_rejected_earlier"] += 1
            elif v["predicate_support_status"] == "uncertain":
                dimension["modality_uncertain_caught"] += 1
            else:
                dimension["modality_uncertain_MISSED"] += 1
        if g["endpoint_identity_correct"] == "ambiguous":
            dimension["identity_ambiguous_total"] += 1
            if v["entity_identity_status"] == "ambiguous_type":
                dimension["identity_ambiguous_caught"] += 1
        if g["predicate_supported"] == "no":
            dimension["predicate_unsupported_total"] += 1
            if v["predicate_support_status"] in ("not_supported", "negated",
                                                 "uncertain"):
                dimension["predicate_unsupported_caught"] += 1

    summary = {
        "phase": "G2.3",
        "evaluated_at": date.today().isoformat(),
        "gold_version": rows[0]["gold_version"],
        "gold_rows": len(rows),
        "gold_labels_are_human_confirmed": False,
        "method": (
            "Each gold span is passed to build_evidence() as both the "
            "quote and the chunk, so the validator is judged on exactly "
            "the text the labeller read. Gold labels were made without "
            "consulting the validator."),
        "strong_impact_confusion": dict(confusion),
        "strong_impact_denominators": {
            "gold_eligible": sum(
                1 for r in results
                if r["gold"]["strong_impact_eligible"] == "yes"),
            "gold_ineligible": sum(
                1 for r in results
                if r["gold"]["strong_impact_eligible"] == "no"),
        },
        "dimension_recall": dict(dimension),
        "disagreement_count": len(disagreements),
        "disagreements": disagreements,
        "caveats": [
            "17 rows is too small for percentages; counts and individual "
            "cases are reported instead.",
            "Gold labels are AI-adjudicated and await human confirmation, "
            "so agreement is weaker evidence than disagreement.",
            "A false negative here means the validator refused a "
            "relationship the labeller accepted. That is a recall cost, "
            "not a safety failure.",
        ],
        "rows": results,
    }

    printable = {k: v for k, v in summary.items()
                 if k not in ("rows", "disagreements")}
    print(json.dumps(printable, indent=2))
    print("\n--- disagreements ---")
    for row in disagreements:
        print(f"\n[{row['eligibility_outcome']}] {row['triple']}")
        print(f"  category : {row['category']}")
        print(f"  span     : {row['source_span'][:120]}")
        print(f"  gold     : {row['gold']['source_support']} / "
              f"modality={row['gold']['modality']} / "
              f"eligible={row['gold']['strong_impact_eligible']}")
        print(f"  validator: {row['validator']['verification_status']} / "
              f"predicate={row['validator']['predicate_support_status']} / "
              f"eligible={row['validator']['strong_impact_eligible']}")
        print(f"  why      : {row['gold_notes'][:170]}")

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
