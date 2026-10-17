"""Day 4 evaluation: content retrieval plus graph impact, measured apart.

The eight benchmark questions from Day 3, plus the four cases the Day 4
plan requires: a technical-content question, a multi-hop impact
question, an unanswerable question, and an ambiguous-entity question.

Metrics are reported separately and named for what they measure. The
behaviour-test pass rate is **not** answer accuracy: this layer returns
evidence, not prose answers, and nothing here judges whether a passage
actually answers the question. No LLM judge is involved.

    python scripts/evaluate_day4.py --json reports/day4-evaluation.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from benchmark_adapter import MANIFEST_PATH, Manifest  # noqa: E402
from investigation import InvestigationService  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

BENCHMARK_IDS = [
    "qst_0025", "qst_0033", "qst_0041", "qst_0074",
    "qst_0089", "qst_0125", "qst_0189", "qst_0232",
]

EXTRA_CASES = [
    {
        "id": "day4_content",
        "kind": "technical_content",
        "question": (
            "What are the three runtime precision settings introduced for "
            "controlling fp32 vs lower precision execution?"
        ),
        "expect": "a source-backed passage from the precision-toggle PR",
    },
    {
        "id": "day4_impact",
        "kind": "multi_hop_impact",
        "question": "What depends on Redwood API?",
        "expect": "a chain-shaped multi-hop path with evidence on every edge",
    },
    {
        "id": "day4_unanswerable",
        "kind": "unanswerable",
        "question": "What is the airspeed velocity of an unladen swallow?",
        "expect": "abstain",
    },
    {
        "id": "day4_ambiguous",
        "kind": "ambiguous_entity",
        "question": "Redwood Inference",
        "expect": "report candidates, assess no impact",
    },
]


def load_benchmark():
    from inspect_dataset import load_questions

    table = load_questions()
    wanted = set(BENCHMARK_IDS)
    return {
        qid: {"question_id": qid, "question_type": qtype, "question": question,
              "expected_doc_ids": list(expected or []), "gold_answer": gold}
        for qid, qtype, question, expected, gold in zip(
            table.column("question_id").to_pylist(),
            table.column("question_type").to_pylist(),
            table.column("question").to_pylist(),
            table.column("expected_doc_ids").to_pylist(),
            table.column("gold_answer").to_pylist(),
        )
        if qid in wanted
    }


def check_evidence_integrity(body: dict, graph) -> dict:
    """Every passage verbatim, every claim cited. Counts the failures."""
    problems = []
    for item in body.get("content_evidence", []):
        if item["status"] == "incomplete":
            continue
        rows = graph.query(
            "MATCH (c:Chunk {id: $id}) RETURN c.text", {"id": item["chunk_id"]}
        ).result_set
        if not rows or item["passage"] not in rows[0][0]:
            problems.append(f"passage not verbatim: {item['evidence_id']}")
    known = {e["evidence_id"] for e in body.get("content_evidence", [])}
    known |= {e["evidence_id"] for e in body.get("edge_evidence", [])}
    unsupported = 0
    for claim in body.get("claims", []):
        if not claim["evidence_ids"]:
            if claim["status"] not in ("inferred_hypothesis", "abstained"):
                unsupported += 1
                problems.append(f"uncited claim not labelled: {claim['claim'][:60]}")
            continue
        for evidence in claim["evidence_ids"]:
            if evidence not in known:
                unsupported += 1
                problems.append(f"claim cites unknown evidence {evidence}")
    return {"problems": problems, "unsupported_claims": unsupported}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    api = GraphRetriever()
    try:
        graph = api.connect()
    except GraphUnavailable as exc:
        print(f"FAIL - {exc}")
        return 1
    service = InvestigationService(api)
    manifest = Manifest.read(MANIFEST_PATH)
    gid = {r["doc_id"]: r["document_id"] for r in manifest.records}
    questions = load_benchmark()

    print("=" * 72)
    print("Day 4 evaluation")
    print("=" * 72)
    print("\nMetrics are reported separately. The behaviour pass rate is NOT")
    print("answer accuracy: this layer returns evidence, not prose answers.")

    results = []
    doc_hits = chunk_hits = 0
    unsupported_total = 0
    integrity_problems: list[str] = []

    print("\n" + "-" * 72)
    print("Benchmark questions (content mode)")
    print("-" * 72)
    for qid in BENCHMARK_IDS:
        case = questions.get(qid)
        if case is None:
            print(f"{qid}: NOT FOUND")
            continue
        body = service.investigate(case["question"], mode="content", max_results=5)
        want = {gid.get(d) for d in case["expected_doc_ids"]} - {None}
        got_docs = [e["document_id"] for e in body["content_evidence"]]
        rank = next((i for i, d in enumerate(got_docs, 1) if d in want), None)
        if rank:
            doc_hits += 1
        if rank == 1:
            chunk_hits += 1
        integrity = check_evidence_integrity(body, graph)
        unsupported_total += integrity["unsupported_claims"]
        integrity_problems.extend(integrity["problems"])

        results.append({
            **{k: case[k] for k in ("question_id", "question_type", "question")},
            "expected_graph_ids": sorted(want),
            "retrieved_document_ids": got_docs,
            "document_recall_rank": rank,
            "answer_status": body["answer_status"],
            "claims": len(body["claims"]),
            "unsupported_claims": integrity["unsupported_claims"],
            "top_evidence": (
                body["content_evidence"][0] if body["content_evidence"] else None
            ),
        })
        print(f"{qid} [{case['question_type']}] "
              f"{'HIT rank ' + str(rank) if rank else 'MISS'}  "
              f"status={body['answer_status']}")

    print("\n" + "-" * 72)
    print("Day 4 required cases")
    print("-" * 72)
    behaviours = []
    for case in EXTRA_CASES:
        body = service.investigate(case["question"], max_results=10, hops=2)
        integrity = check_evidence_integrity(body, graph)
        unsupported_total += integrity["unsupported_claims"]
        integrity_problems.extend(integrity["problems"])

        if case["kind"] == "technical_content":
            passed = bool(body["content_evidence"]) and all(
                e["passage"] for e in body["content_evidence"]
                if e["status"] != "incomplete"
            )
            detail = f"{len(body['content_evidence'])} passage(s) with provenance"
        elif case["kind"] == "multi_hop_impact":
            supported = [p for p in body["impact_paths"] if p["supports_impact_claim"]]
            multi = [p for p in supported if p["hops"] >= 2]
            every_edge_cited = all(
                rel.get("evidence_id")
                for p in supported for rel in p["relationships"]
            )
            passed = bool(multi) and every_edge_cited
            detail = (
                f"{len(multi)} multi-hop chain(s); evidence on every edge="
                f"{every_edge_cited}"
            )
        elif case["kind"] == "unanswerable":
            passed = body["answer_status"] == "abstained"
            detail = f"answer_status={body['answer_status']}"
        else:
            passed = (
                body["resolved_entity"] is None
                and len(body["ambiguities"]) >= 2
                and not [p for p in body["impact_paths"] if p["supports_impact_claim"]]
            )
            detail = f"{len(body['ambiguities'])} candidates, no impact assessed"

        behaviours.append({
            "id": case["id"], "kind": case["kind"], "question": case["question"],
            "expected": case["expect"], "passed": passed, "detail": detail,
            "answer_status": body["answer_status"],
            "mode_used": body["mode_used"],
            "unsupported_claims": integrity["unsupported_claims"],
        })
        print(f"  [{'PASS' if passed else 'FAIL'}] {case['kind']:20} {detail[:60]}")

    abstention_cases = [b for b in behaviours if b["kind"] in ("unanswerable",)]
    correct_abstentions = sum(1 for b in abstention_cases if b["passed"])
    benchmark_abstained = sum(
        1 for r in results if r["answer_status"] == "abstained"
    )
    passed_behaviours = sum(b["passed"] for b in behaviours)

    print("\n" + "=" * 72)
    print("Metrics, reported separately")
    print("=" * 72)
    print(f"  document recall (top 5)        {doc_hits}/{len(results)}"
          f"   (Day 3 graph-only: 2/8)")
    print(f"  top-1 document precision       {chunk_hits}/{len(results)}")
    print(f"  behaviour-test pass rate       {passed_behaviours}/{len(behaviours)}"
          f"   (NOT answer accuracy)")
    print(f"  unsupported claims             {unsupported_total}")
    print(f"  evidence integrity problems    {len(integrity_problems)}")
    print(f"  correct abstentions            {correct_abstentions}/{len(abstention_cases)}")
    print(f"  benchmark questions abstained  {benchmark_abstained}/{len(results)}")
    if integrity_problems:
        print("\n  integrity problems:")
        for problem in integrity_problems[:10]:
            print(f"    - {problem}")

    print("\nLimitations")
    print("  - Lexical retrieval finds wording, not meaning. A passage that")
    print("    answers in different words is missed.")
    print("  - Nothing here judges whether a retrieved passage actually")
    print("    answers the question. That needs a human or a separate eval.")
    print("  - Twelve questions is a smoke evaluation, not a benchmark result.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "benchmark_questions": results,
                    "required_cases": behaviours,
                    "metrics": {
                        "document_recall_hits": doc_hits,
                        "document_recall_total": len(results),
                        "top1_precision": chunk_hits,
                        "behaviour_passed": passed_behaviours,
                        "behaviour_total": len(behaviours),
                        "unsupported_claims": unsupported_total,
                        "evidence_integrity_problems": len(integrity_problems),
                        "correct_abstentions": correct_abstentions,
                        "abstention_cases": len(abstention_cases),
                    },
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nWritten to {args.json}")

    return 0 if passed_behaviours == len(behaviours) and unsupported_total == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
