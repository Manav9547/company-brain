"""Score extractor output against the labelled real-corpus eval set.

Phase 3. Measures recall on labelled technical dependencies, precision
on what was produced, direction accuracy, exact-quote validity, and
false positives attributable to negation, hypothetical language,
path prefixes or plain context.

Reads an extraction result that already exists on disk, so scoring
costs no API calls and the same run can be re-scored after a prompt
change.

    python scripts/evaluate_extraction_recall.py
    python scripts/evaluate_extraction_recall.py --extraction reports/other.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
EVAL_SET = PROJECT_ROOT / "reports" / "phase3-extraction-eval-set.json"
DEFAULT_EXTRACTION = PROJECT_ROOT / "reports" / "chain-demo-extraction.json"
CACHE = PROJECT_ROOT / "data" / "benchmark" / "cache" / "documents"
OUT = PROJECT_ROOT / "reports" / "phase3-extraction-recall.json"

TECHNICAL_PREDICATES = {"DEPENDS_ON", "CALLS", "PART_OF_SYSTEM", "AFFECTS"}


def norm(value) -> str:
    return re.sub(r"[^a-z0-9]+", "", (value or "").lower())


def same_entity(a, b) -> bool:
    """Lenient on surface form, strict on identity.

    'origin-mapper' and 'Origin-mapper service' are the same thing;
    'private-installer' and 'indexer' are not.
    """
    x, y = norm(a), norm(b)
    if not x or not y:
        return False
    return x == y or x in y or y in x


def load_document_text(doc_id: str) -> str:
    for path in CACHE.glob("*/*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload["doc_id"] == doc_id:
            return payload["content"]
    return ""


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extraction", default=str(DEFAULT_EXTRACTION))
    parser.add_argument("--label", default="baseline")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    spec = json.loads(EVAL_SET.read_text(encoding="utf-8"))
    extraction = json.loads(Path(args.extraction).read_text(encoding="utf-8"))
    produced = extraction.get("edges", [])
    source_text = load_document_text(spec["document_id"])

    positives = [c for c in spec["cases"] if c["label"] == "technical_dependency"]
    forbidden = [c for c in spec["cases"] if c.get("forbidden_edge")]

    # --- recall over labelled technical dependencies -----------------
    recall_rows = []
    for case in positives:
        match = None
        for edge in produced:
            if (same_entity(edge["subject"], case["expected_subject"])
                    and same_entity(edge["object"], case["expected_object"])):
                match = edge
                break
        recall_rows.append({
            "id": case["id"],
            "expected": f"{case['expected_subject']} -{case['expected_predicate']}-> "
                        f"{case['expected_object']}",
            "found": bool(match),
            "produced_predicate": match["predicate"] if match else None,
            "predicate_correct": bool(
                match and match["predicate"] == case["expected_predicate"]),
            "direction_correct": bool(match),
            "sentence": case["sentence"][:120],
        })

    # --- false positives: forbidden edges that were produced ---------
    fp_rows = []
    for case in forbidden:
        want_s, want_o = case["forbidden_edge"]
        hit = next((e for e in produced
                    if same_entity(e["subject"], want_s)
                    and same_entity(e["object"], want_o)), None)
        fp_rows.append({
            "id": case["id"], "label": case["label"],
            "forbidden": f"{want_s} -> {want_o}",
            "produced": bool(hit),
            "produced_predicate": hit["predicate"] if hit else None,
            "is_technical_predicate": bool(
                hit and hit["predicate"] in TECHNICAL_PREDICATES),
        })

    # --- precision over technical-predicate edges actually produced --
    labelled_pairs = {
        (norm(c["expected_subject"]), norm(c["expected_object"]))
        for c in positives}
    technical_edges = [e for e in produced
                       if e["predicate"] in TECHNICAL_PREDICATES]
    precision_rows = []
    for edge in technical_edges:
        supported = any(
            same_entity(edge["subject"], c["expected_subject"])
            and same_entity(edge["object"], c["expected_object"])
            for c in positives)
        precision_rows.append({
            "edge": f"{edge['subject']} -{edge['predicate']}-> {edge['object']}",
            "matches_a_labelled_dependency": supported,
        })

    # --- exact-quote validity against the source document ------------
    quote_rows = []
    for edge in produced:
        quote = edge.get("quote") or ""
        quote_rows.append({
            "edge": f"{edge['subject']} -{edge['predicate']}-> {edge['object']}",
            "has_quote": bool(quote),
            "verbatim_in_document": bool(quote and quote in source_text),
        })

    found = sum(1 for r in recall_rows if r["found"])
    pred_ok = sum(1 for r in recall_rows if r["predicate_correct"])
    fp_produced = sum(1 for r in fp_rows if r["produced"])
    fp_technical = sum(1 for r in fp_rows if r["is_technical_predicate"])
    prec_ok = sum(1 for r in precision_rows
                  if r["matches_a_labelled_dependency"])
    verbatim = sum(1 for r in quote_rows if r["verbatim_in_document"])

    summary = {
        "scored_at": date.today().isoformat(),
        "run_label": args.label,
        "extraction_file": str(Path(args.extraction).name),
        "eval_set_version": spec["version"],
        "document_id": spec["document_id"],
        "counts": {
            "labelled_technical_dependencies": len(positives),
            "recalled": found,
            "recalled_with_correct_predicate": pred_ok,
            "edges_produced_total": len(produced),
            "edges_with_technical_predicate": len(technical_edges),
            "technical_edges_matching_a_labelled_dependency": prec_ok,
            "forbidden_cases": len(fp_rows),
            "forbidden_edges_produced": fp_produced,
            "forbidden_edges_produced_as_technical": fp_technical,
            "edges_with_quote_verbatim_in_document": verbatim,
        },
        "rates_note": (
            "Denominators are small and stated beside every count. "
            "Rates are given only where the denominator is at least 4."),
        "recall": recall_rows,
        "precision": precision_rows,
        "false_positives": fp_rows,
        "quote_validity": quote_rows,
    }

    print(json.dumps(summary["counts"], indent=2))
    print(f"\n-- recall on {len(positives)} labelled dependencies --")
    for r in recall_rows:
        mark = "FOUND  " if r["found"] else "MISSED "
        extra = (f" (as {r['produced_predicate']})"
                 if r["found"] and not r["predicate_correct"] else "")
        print(f"  {mark} {r['id']}: {r['expected']}{extra}")
    print(f"\n-- false-positive controls --")
    for r in fp_rows:
        mark = "PRODUCED" if r["produced"] else "avoided "
        print(f"  {mark} {r['id']} [{r['label']}]: {r['forbidden']}"
              + (f" as {r['produced_predicate']}" if r["produced"] else ""))
    print(f"\n-- quote validity: {verbatim}/{len(quote_rows)} verbatim in source --")
    for r in quote_rows:
        if not r["verbatim_in_document"]:
            print(f"  NOT VERBATIM: {r['edge']}")

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
