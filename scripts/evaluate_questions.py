"""Small, manually auditable evaluation of the retrieval layer.

Not a benchmark score. Eight benchmark questions plus five constructed
behaviour cases, each checkable by hand against its source document.
Eight questions say nothing about accuracy over 500; they say whether
the plumbing returns the right evidence for cases we can read.

What is measured, per benchmark question:

* **document recall** -- do the documents reachable from the entities
  linked in the question include the benchmark's `expected_doc_ids`?
  That is the honest question to ask of this layer. These are factual
  questions about document content, and the API retrieves entities and
  provenance, not prose answers; it does not attempt the gold answer.
* **evidence correctness** -- does every returned relationship carry a
  fact and a reachable source document?
* **abstention** -- when nothing resolves, does it say so rather than
  guess?

    python scripts/evaluate_questions.py
    python scripts/evaluate_questions.py --json reports/day3-evaluation.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from benchmark_adapter import MANIFEST_PATH, Manifest  # noqa: E402
from evidence import claim_to_dict  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

# Chosen to span source types and question types, all linked to the 30
# ingested documents. Fixed list so the evaluation is reproducible.
BENCHMARK_QUESTION_IDS = [
    "qst_0025",  # confluence - runbook, latency escalation threshold
    "qst_0033",  # fireflies  - security review, audit log retention
    "qst_0041",  # fireflies  - AWS Marketplace, cross-region failover
    "qst_0074",  # github     - v1 chat compat, invalid tool schemas
    "qst_0089",  # github     - runtime precision settings
    "qst_0125",  # github     - autoscaling formula
    "qst_0189",  # confluence - installer provenance (semantic)
    "qst_0232",  # github     - tool-result merge policy (semantic)
]


def load_benchmark_questions() -> dict[str, dict]:
    from inspect_dataset import load_questions

    table = load_questions()
    wanted = set(BENCHMARK_QUESTION_IDS)
    rows = zip(
        table.column("question_id").to_pylist(),
        table.column("question_type").to_pylist(),
        table.column("question").to_pylist(),
        table.column("expected_doc_ids").to_pylist(),
        table.column("gold_answer").to_pylist(),
    )
    return {
        qid: {
            "question_id": qid,
            "question_type": qtype,
            "question": question,
            "expected_doc_ids": list(expected or []),
            "gold_answer": gold,
        }
        for qid, qtype, question, expected, gold in rows
        if qid in wanted
    }


def graph_id_for(dataset_doc_id: str, manifest: Manifest) -> str | None:
    for record in manifest.records:
        if record["doc_id"] == dataset_doc_id:
            return record["document_id"]
    return None


def evaluate_question(api: GraphRetriever, case: dict, manifest: Manifest) -> dict:
    linked = api.link_entities(case["question"], limit=8)
    expected_graph_ids = {
        gid
        for gid in (graph_id_for(d, manifest) for d in case["expected_doc_ids"])
        if gid
    }

    retrieved: set[str] = set()
    per_entity = []
    claims_checked = 0
    claims_without_fact = 0
    claims_without_docs = 0

    for candidate in linked:
        docs = {
            row["document_id"] for row in api.evidence_for(candidate.id, limit=50)
        }
        retrieved |= docs
        per_entity.append(
            {
                "id": candidate.id,
                "name": candidate.name,
                "type": candidate.type,
                "documents": sorted(docs),
            }
        )
        for claim in api.one_hop(candidate.id, limit=25):
            data = claim_to_dict(claim)
            claims_checked += 1
            if not data["fact"]:
                claims_without_fact += 1
            if not data["provenance"]["document_ids"]:
                claims_without_docs += 1

    hit = bool(expected_graph_ids & retrieved)
    missing = sorted(expected_graph_ids - retrieved)

    return {
        **{k: case[k] for k in ("question_id", "question_type", "question")},
        "expected_doc_ids": case["expected_doc_ids"],
        "expected_graph_ids": sorted(expected_graph_ids),
        "linked_entities": per_entity,
        "retrieved_document_ids": sorted(retrieved),
        "document_recall_hit": hit,
        "missing_expected_documents": missing,
        "claims_checked": claims_checked,
        "claims_without_fact": claims_without_fact,
        "claims_without_provenance": claims_without_docs,
        "abstained": not linked,
        "gold_answer": case["gold_answer"],
    }


def behaviour_cases(api: GraphRetriever) -> list[dict]:
    """The five behaviours the milestone requires exercising."""
    results = []

    # 1. direct relationship
    entity, _ = api.resolve("Redwood API")
    direct = [
        claim_to_dict(c)
        for c in api.one_hop(entity.id, rel_types=["DEPENDS_ON", "PART_OF_SYSTEM"])
    ] if entity else []
    results.append(
        {
            "case": "direct_relationship",
            "input": "Redwood API",
            "passed": bool(direct) and all(d["fact"] for d in direct),
            "detail": f"{len(direct)} one-hop dependency relationship(s), all with facts",
            "sample": direct[:2],
        }
    )

    # 2. multi-hop path
    paths = api.impact_paths(entity.id, hops=2, limit=50) if entity else []
    chains = [p for p in paths if p["hops"] >= 2 and p["supports_impact_claim"]]
    results.append(
        {
            "case": "multi_hop_path",
            "input": "Redwood API (2 hops)",
            "passed": bool(chains),
            "detail": (
                f"{len(chains)} direction-consistent 2-hop path(s); "
                f"{len(paths) - len(chains)} path(s) downgraded"
            ),
            "sample": [
                {
                    "chain": [n["name"] for n in p["entities"]],
                    "rel_types": [r["rel_type"] for r in p["relationships"]],
                    "shape": p["path_shape"],
                }
                for p in chains[:2]
            ],
        }
    )

    # 3. missing entity
    found, candidates = api.resolve("zzz-no-such-entity-zzz")
    results.append(
        {
            "case": "missing_entity",
            "input": "zzz-no-such-entity-zzz",
            "passed": found is None and not candidates,
            "detail": "resolver returned no entity and no candidates",
        }
    )

    # 4. ambiguous entity name
    found, candidates = api.resolve("Redwood Inference")
    results.append(
        {
            "case": "ambiguous_entity",
            "input": "Redwood Inference",
            "passed": found is None and len(candidates) >= 2,
            "detail": (
                f"{len(candidates)} candidates returned without choosing: "
                + ", ".join(f"{c.name} ({c.type})" for c in candidates)
            ),
        }
    )

    # 5. RELATED_TO must not be a dependency
    weak = []
    for candidate in api.search_entities("Redwood", limit=20):
        for claim in api.one_hop(candidate.id, rel_types=["RELATED_TO"], limit=20):
            weak.append(claim_to_dict(claim))
    results.append(
        {
            "case": "related_to_not_a_dependency",
            "input": "all RELATED_TO edges around 'Redwood*'",
            "passed": bool(weak) and not any(w["supports_impact_claim"] for w in weak),
            "detail": (
                f"{len(weak)} RELATED_TO edge(s) examined; "
                f"{sum(w['supports_impact_claim'] for w in weak)} marked impact-eligible "
                "(must be 0)"
            ),
            "sample": [
                {
                    "triple": f"{w['source']['name']} -[RELATED_TO]-> {w['target']['name']}",
                    "evidence_level": w["evidence_level"],
                    "reason": w["evidence_reasons"][0] if w["evidence_reasons"] else "",
                }
                for w in weak[:2]
            ],
        }
    )

    # 6. the Day 2 mis-bound relationship
    oncall, _ = api.resolve("Oncall SRE")
    mis_bound = []
    if oncall:
        mis_bound = [
            claim_to_dict(c)
            for c in api.one_hop(oncall.id, limit=25)
            if c.target_name == "Redwood API"
        ]
    excluded = all(not m["supports_impact_claim"] for m in mis_bound)
    results.append(
        {
            "case": "known_wrong_target_excluded",
            "input": "(Oncall SRE) -[OWNS]-> (Redwood API)",
            "passed": bool(mis_bound) and excluded,
            "detail": (
                "the Day 2 audit found this edge's target wrong (the source says "
                "Oncall SRE owns the monitoring dashboard, not the API). It is "
                f"{'excluded from' if excluded else 'PRESENT IN'} impact results "
                "because OWNS is not a dependency predicate."
            ),
            "sample": mis_bound[:1],
        }
    )
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="write full results to JSON")
    args = parser.parse_args()

    api = GraphRetriever()
    try:
        api.connect()
    except GraphUnavailable as exc:
        print(f"FAIL - {exc}")
        return 1

    manifest = Manifest.read(MANIFEST_PATH)
    questions = load_benchmark_questions()

    print("=" * 70)
    print("Day 3 retrieval evaluation")
    print("=" * 70)
    print(f"\nGraph     {api.graph_name}")
    print(f"Questions {len(questions)} benchmark + 6 behaviour cases")
    print("\nNote: these are factual questions about document content. This")
    print("layer retrieves entities and provenance, not prose answers, so")
    print("the measure is whether the expected source document is reached.")

    results = []
    print("\n" + "-" * 70)
    for qid in BENCHMARK_QUESTION_IDS:
        case = questions.get(qid)
        if case is None:
            print(f"{qid}: NOT FOUND in the question set")
            continue
        outcome = evaluate_question(api, case, manifest)
        results.append(outcome)
        mark = "HIT " if outcome["document_recall_hit"] else "MISS"
        print(f"\n{qid} [{outcome['question_type']}] {mark}")
        print(f"  Q  {outcome['question'][:92]}")
        print(f"  linked     {[e['name'] for e in outcome['linked_entities']][:5]}")
        print(f"  expected   {outcome['expected_graph_ids']}")
        if outcome["missing_expected_documents"]:
            print(f"  MISSING    {outcome['missing_expected_documents']}")
        print(
            f"  claims     {outcome['claims_checked']} checked, "
            f"{outcome['claims_without_fact']} without fact, "
            f"{outcome['claims_without_provenance']} without provenance"
        )

    hits = sum(r["document_recall_hit"] for r in results)
    abstentions = sum(r["abstained"] for r in results)

    print("\n" + "-" * 70)
    print("Behaviour cases")
    print("-" * 70)
    behaviours = behaviour_cases(api)
    for case in behaviours:
        print(f"\n  [{'PASS' if case['passed'] else 'FAIL'}] {case['case']}")
        print(f"        input : {case['input']}")
        print(f"        detail: {case['detail'][:110]}")

    print("\n" + "=" * 70)
    print(f"Document recall     {hits}/{len(results)} questions reached an "
          f"expected document")
    print(f"Abstentions         {abstentions} (no entity linked)")
    no_fact = sum(r["claims_without_fact"] for r in results)
    no_prov = sum(r["claims_without_provenance"] for r in results)
    total_claims = sum(r["claims_checked"] for r in results)
    print(f"Claims inspected    {total_claims}")
    print(f"  without fact      {no_fact}")
    print(f"  without provenance{no_prov}")
    passed = sum(c["passed"] for c in behaviours)
    print(f"Behaviour cases     {passed}/{len(behaviours)} passed")
    print("\nEight questions is a smoke evaluation, not a benchmark result.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "graph": api.graph_name,
                    "benchmark_questions": results,
                    "behaviour_cases": behaviours,
                    "summary": {
                        "document_recall_hits": hits,
                        "questions": len(results),
                        "abstentions": abstentions,
                        "claims_inspected": total_claims,
                        "claims_without_fact": no_fact,
                        "claims_without_provenance": no_prov,
                        "behaviour_passed": passed,
                        "behaviour_total": len(behaviours),
                    },
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nWritten to {args.json}")

    return 0 if passed == len(behaviours) else 1


if __name__ == "__main__":
    raise SystemExit(main())
