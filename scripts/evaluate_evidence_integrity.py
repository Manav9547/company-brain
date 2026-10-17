"""Phase E evaluation: eight metrics, measured separately.

Deliberately does not collapse into one score. Document recall, passage
relevance and answer-bearing evidence measure three different things,
and the audit showed they disagree: 5/8 documents retrieved, but only
4/8 where the retrieved passage carries the answer.

    python scripts/evaluate_evidence_integrity.py \
        --json reports/evidence-integrity-evaluation.json
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from benchmark_adapter import MANIFEST_PATH, Manifest  # noqa: E402
from investigation import InvestigationService  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

QUESTION_IDS = [
    "qst_0025", "qst_0033", "qst_0041", "qst_0074",
    "qst_0089", "qst_0125", "qst_0189", "qst_0232",
]

# A distinctive token from each benchmark gold_answer. A lower-bound
# signal only: a passage can state the fact in other words and be
# scored a miss, so misses are adjudicated by hand in the report.
GOLD_FACT_TOKENS = {
    "qst_0025": ["2000", "10 minutes"],
    "qst_0033": ["400"],
    "qst_0041": ["not enabled", "unless", "not fail over"],
    "qst_0074": ["422"],
    "qst_0089": ["strict", "balanced"],
    "qst_0125": ["alpha", "sqrt", "p95"],
    "qst_0189": ["origins"],
    "qst_0232": ["merge", "backoff"],
}

# Subject words that indicate the passage is at least about the right
# topic, even if it does not carry the answer.
SUBJECT_TOKENS = {
    "qst_0025": ["latency", "escalat", "p95", "percentile"],
    "qst_0033": ["audit log", "retention", "retain"],
    "qst_0041": ["failover", "fallback", "cross-region", "region"],
    "qst_0074": ["schema", "tool", "function", "validation"],
    "qst_0089": ["precision", "fp32"],
    "qst_0125": ["autoscal", "variance", "demand"],
    "qst_0189": ["provenance", "installer", "supply chain", "artifact"],
    "qst_0232": ["tool result", "merge", "parallel", "retry"],
}


def load_questions_map():
    from inspect_dataset import load_questions

    table = load_questions()
    wanted = set(QUESTION_IDS)
    return {
        qid: {"question": q, "expected": list(e or []), "gold": g}
        for qid, q, e, g in zip(
            table.column("question_id").to_pylist(),
            table.column("question").to_pylist(),
            table.column("expected_doc_ids").to_pylist(),
            table.column("gold_answer").to_pylist(),
        )
        if qid in wanted
    }


def contains_any(text: str, tokens) -> bool:
    lowered = (text or "").casefold()
    return any(token.casefold() in lowered for token in tokens)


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
    questions = load_questions_map()

    print("=" * 78)
    print("Evidence-integrity evaluation — eight metrics, measured separately")
    print("=" * 78)
    print("\nDocument recall is NOT answer accuracy. The gold-fact check is a")
    print("lexical lower bound and can miss paraphrases.\n")

    rows = []
    for qid in QUESTION_IDS:
        case = questions[qid]
        want = {gid.get(d) for d in case["expected"]} - {None}

        started = time.perf_counter()
        body = service.investigate(case["question"], mode="content", max_results=5)
        elapsed = time.perf_counter() - started

        shown = body["content_evidence"]
        rejected = body["retrieved_but_irrelevant"]
        all_items = shown + rejected

        doc_hit = any(e["document_id"] in want for e in all_items)
        doc_hit_shown = any(e["document_id"] in want for e in shown)
        expected_items = [e for e in shown if e["document_id"] in want]

        relevant = bool(shown) and contains_any(
            " ".join(e["passage"] for e in shown), SUBJECT_TOKENS[qid]
        )
        gold_supported = bool(expected_items) and contains_any(
            " ".join(e["passage"] for e in expected_items), GOLD_FACT_TOKENS[qid]
        )

        citation_valid = True
        for item in shown:
            found = graph.query(
                "MATCH (c:Chunk {id: $id}) RETURN c.text", {"id": item["chunk_id"]}
            ).result_set
            if not found or item["passage"] not in found[0][0]:
                citation_valid = False

        abstained = body["answer_status"] in (
            "abstained", "insufficient_evidence"
        )
        abstained_well = abstained == (not gold_supported)

        rows.append({
            "question_id": qid,
            "answer_status": body["answer_status"],
            "retrieval_outcome": body["retrieval_outcome"],
            "expected_document_retrieved": doc_hit,
            "expected_document_shown": doc_hit_shown,
            "relevant_passage": relevant,
            "gold_fact_supported": gold_supported,
            "citation_valid": citation_valid,
            "abstained_appropriately": abstained_well,
            "shown": len(shown),
            "rejected": len(rejected),
            "latency_s": round(elapsed, 2),
        })

    def tick(value):
        return "yes" if value else "no"

    print(f"{'qid':10}{'doc':5}{'relevant':10}{'gold':6}{'cite':6}"
          f"{'abstain-ok':12}{'status':24}")
    print("-" * 78)
    for row in rows:
        print(
            f"{row['question_id']:10}"
            f"{tick(row['expected_document_retrieved']):5}"
            f"{tick(row['relevant_passage']):10}"
            f"{tick(row['gold_fact_supported']):6}"
            f"{tick(row['citation_valid']):6}"
            f"{tick(row['abstained_appropriately']):12}"
            f"{row['answer_status']:24}"
        )

    total = len(rows)
    metrics = {
        "document_recall": sum(r["expected_document_retrieved"] for r in rows),
        "passage_relevance": sum(r["relevant_passage"] for r in rows),
        "answer_bearing_evidence": sum(r["gold_fact_supported"] for r in rows),
        "citation_integrity": sum(r["citation_valid"] for r in rows),
        "abstention_quality": sum(r["abstained_appropriately"] for r in rows),
        "questions": total,
    }

    print("\n" + "=" * 78)
    print("Metrics")
    print("=" * 78)
    print(f"  1 document recall           {metrics['document_recall']}/{total}"
          "   expected document retrieved at all")
    print(f"  2 passage relevance         {metrics['passage_relevance']}/{total}"
          "   a shown passage is about the subject")
    print(f"  3 answer-bearing evidence   {metrics['answer_bearing_evidence']}/{total}"
          "   expected doc's passage carries the fact")
    print(f"  4 citation integrity        {metrics['citation_integrity']}/{total}"
          "   every quote verbatim in its chunk")
    print(f"  5 abstention quality        {metrics['abstention_quality']}/{total}"
          "   abstained iff no answer-bearing evidence")

    # 6-7: relationship evidence and impact quality.
    impact = service.investigate("What depends on Redwood API?", mode="impact",
                                 hops=2, max_results=25)
    edges = impact["edge_evidence"]
    shows = sum(1 for e in edges if e["shows_relationship"])
    fully = sum(1 for p in impact["impact_paths"]
                if p["supports_impact_claim"] and p.get("fully_evidenced"))
    supported_paths = [p for p in impact["impact_paths"]
                       if p["supports_impact_claim"]]
    print(f"  6 relationship evidence     {shows}/{len(edges)}"
          "   edge passages naming both endpoints")
    print(f"  7 impact quality            {fully}/{len(supported_paths)}"
          "   paths evidenced at every hop")

    # 8: determinism.
    repeat = service.investigate(questions["qst_0089"]["question"],
                                 mode="content", max_results=5)
    again = service.investigate(questions["qst_0089"]["question"],
                                mode="content", max_results=5)
    deterministic = [e["chunk_id"] for e in repeat["content_evidence"]] == [
        e["chunk_id"] for e in again["content_evidence"]
    ]
    mean_latency = sum(r["latency_s"] for r in rows) / max(total, 1)
    print(f"  8 determinism / latency     {'stable' if deterministic else 'UNSTABLE'}"
          f"   mean {mean_latency:.2f}s per question")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps(
                {
                    "per_question": rows,
                    "metrics": metrics,
                    "relationship_evidence": {
                        "edges_with_both_endpoints": shows,
                        "edges_total": len(edges),
                    },
                    "impact_quality": {
                        "fully_evidenced_paths": fully,
                        "supported_paths": len(supported_paths),
                    },
                    "deterministic": deterministic,
                    "mean_latency_s": round(mean_latency, 2),
                },
                indent=2, ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        print(f"\nWritten to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
