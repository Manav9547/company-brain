"""Apply the gate variants to the seven-document output. Read-only.

Phase D workstream 3. The gold-set comparison measures the gate
against human labels; this measures it against fresh, unlabelled
extractor output from documents the gate has never seen.

There are no gold labels for these documents, so nothing here is a
precision or recall figure. What it can answer is narrower and still
useful:

* how many occurrences each variant would admit at gate level;
* whether the variants actually diverge on real output, or only on
  the handful of gold rows;
* which entity types appear, and how many fail closed.

Reads the Part3 pilot graph. No writes, no production imports.

    python scripts/evaluate_gate_generalization.py --write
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
from retrieval import GraphRetriever  # noqa: E402

OUT = PROJECT_ROOT / "reports" / "phase-d-gate-generalization.json"
DEFAULT_GRAPH = "CompanyBrainG23PilotPart3"

AMBIGUOUS_NAMES = frozenset({
    "Redwood Inference", "Redwood", "Dedicated", "Hosted", "Private"})
IMPACT_PREDICATES = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", default=DEFAULT_GRAPH)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()

    g = GraphRetriever(graph_name=args.graph).connect()
    rows = g.query(
        "MATCH (s:__Entity__)-[r:RELATES]->(t:__Entity__) "
        "OPTIONAL MATCH (d:Document)-[:PART_OF]->(c:Chunk {id: r.quote_chunk_id}) "
        "RETURN s.name, s.type, r.rel_type, t.name, t.type, "
        "r.source_quote, c.text, d.id"
    ).result_set

    results = []
    for (s_name, s_type, predicate, t_name, t_type,
         quote, chunk_text, doc_id) in rows:
        record = build_evidence(
            chunk_id=doc_id or "", chunk_text=chunk_text or quote or "",
            document_id=doc_id or "", quote=quote or "",
            subject_id=(s_name or "").lower(), subject_name=s_name or "",
            subject_type=s_type or "",
            object_id=(t_name or "").lower(), object_name=t_name or "",
            object_type=t_type or "", predicate=predicate or "",
            ambiguous_names=AMBIGUOUS_NAMES)
        baseline = record.strong_impact_eligible

        per_variant = {}
        for variant in ALL_VARIANTS:
            decision = evaluate_gate(variant, s_type, t_type)
            per_variant[variant] = {
                "gate_passes": decision.passes,
                "composed_eligible": compose(baseline, decision),
                "reason": decision.reason,
            }
        results.append({
            "triple": f"{s_name} -{predicate}-> {t_name}",
            "types": f"{s_type}/{t_type}",
            "predicate": predicate,
            "is_impact_predicate": predicate in IMPACT_PREDICATES,
            "quote": (quote or "")[:140],
            "verification_status": record.verification_status,
            "current_eligible": baseline,
            "variants": per_variant,
        })

    impact_rows = [r for r in results if r["is_impact_predicate"]]

    summary = {
        "phase": "G2.3.1 Phase D",
        "step": "workstream 3 - gate generalization on unseen documents",
        "evaluated_at": date.today().isoformat(),
        "graph": args.graph,
        "status": "OFFLINE. No variant enabled. No gold labels exist for "
                  "these documents, so no precision or recall is reported.",
        "edges_examined": len(results),
        "impact_predicate_edges": len(impact_rows),
        "predicate_distribution": dict(Counter(
            r["predicate"] for r in results)),
        "entity_type_distribution": dict(Counter(
            t for r in results for t in r["types"].split("/"))),
        "current_policy_admissions": sum(
            1 for r in results if r["current_eligible"]),
        "by_variant": {
            variant: {
                "gate_passes": sum(
                    1 for r in results if r["variants"][variant]["gate_passes"]),
                "composed_eligible": sum(
                    1 for r in results
                    if r["variants"][variant]["composed_eligible"]),
                "gate_passes_impact_predicates_only": sum(
                    1 for r in impact_rows
                    if r["variants"][variant]["gate_passes"]),
            } for variant in ALL_VARIANTS
        },
        "divergence": {
            "definition": (
                "Edges where strict_allowlist and component_anchored "
                "disagree at gate level. These are the cases the choice "
                "of variant actually decides."),
            "count": sum(
                1 for r in results
                if r["variants"]["strict_allowlist"]["gate_passes"]
                != r["variants"]["component_anchored"]["gate_passes"]),
            "examples": [
                {"triple": r["triple"], "types": r["types"],
                 "predicate": r["predicate"],
                 "strict": r["variants"]["strict_allowlist"]["gate_passes"],
                 "anchored": r["variants"]["component_anchored"]["gate_passes"]}
                for r in results
                if r["variants"]["strict_allowlist"]["gate_passes"]
                != r["variants"]["component_anchored"]["gate_passes"]
            ][:25],
        },
        "fail_closed": {
            "count": sum(
                1 for r in results
                if r["variants"]["component_anchored"]["reason"].startswith(
                    "fail closed")),
            "note": "Edges with a missing, Unknown or unrecognised type.",
        },
        "impact_predicate_cases": [
            {"triple": r["triple"], "types": r["types"],
             "verification_status": r["verification_status"],
             "current_eligible": r["current_eligible"],
             "quote": r["quote"],
             "gate": {v: r["variants"][v]["gate_passes"]
                      for v in ALL_VARIANTS}}
            for r in impact_rows
        ],
        "rows": results,
    }

    printable = {k: v for k, v in summary.items()
                 if k not in ("rows", "impact_predicate_cases")}
    print(json.dumps(printable, indent=2))
    print(f"\n--- {len(impact_rows)} impact-predicate edges ---")
    for row in summary["impact_predicate_cases"]:
        print(f"\n  {row['triple']}  [{row['types']}]")
        print(f"    status={row['verification_status']} "
              f"current_eligible={row['current_eligible']}")
        print(f"    gate: {row['gate']}")
        print(f"    quote: {row['quote'][:110]}")

    if args.write:
        OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(f"\nwritten: {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
