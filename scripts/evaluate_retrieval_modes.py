"""Phase C: evaluate lexical, vector and hybrid on the same eight questions.

Metrics are reported per mode and never collapsed into one score.
Document recall is not answer accuracy, and topical relevance without
the requested fact is not answer-bearing.

The gold-fact check is a lexical lower bound: a passage can state the
fact in other words and be scored a miss. Disagreements between modes
are printed in full so they can be adjudicated by hand.

    python scripts/evaluate_retrieval_modes.py \
        --json reports/phase-f-retrieval-modes.json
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

MODES = ("lexical", "vector", "hybrid")

QUESTION_IDS = [
    "qst_0025", "qst_0033", "qst_0041", "qst_0074",
    "qst_0089", "qst_0125", "qst_0189", "qst_0232",
]

GOLD_FACT_TOKENS = {
    "qst_0025": ["2000", "10 minutes"],
    "qst_0033": ["400"],
    "qst_0041": ["not enabled", "not fail over", "unless"],
    "qst_0074": ["422"],
    "qst_0089": ["strict", "balanced"],
    "qst_0125": ["alpha", "sqrt", "p95"],
    "qst_0189": ["origins"],
    "qst_0232": ["merge", "backoff"],
}

SUBJECT_TOKENS = {
    "qst_0025": ["latency", "escalat", "p95", "percentile"],
    "qst_0033": ["audit log", "retention", "retain"],
    "qst_0041": ["failover", "fallback", "cross-region"],
    "qst_0074": ["schema", "tool", "function", "validation"],
    "qst_0089": ["precision", "fp32"],
    "qst_0125": ["autoscal", "variance", "demand"],
    "qst_0189": ["provenance", "installer", "supply chain", "artifact"],
    "qst_0232": ["tool result", "merge", "parallel", "retry"],
}


def load_questions():
    from inspect_dataset import load_questions as load

    table = load()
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


def contains_any(text, tokens):
    lowered = (text or "").casefold()
    return any(t.casefold() in lowered for t in tokens)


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
    questions = load_questions()

    print("=" * 96)
    print("Phase C — lexical vs vector vs hybrid, eight questions")
    print("=" * 96)
    print("\nDocument recall is NOT answer accuracy. Topical relevance without")
    print("the requested fact is NOT answer-bearing. The gold-fact check is a")
    print("lexical lower bound and can miss paraphrases.\n")

    rows = []
    for qid in QUESTION_IDS:
        case = questions[qid]
        want = {gid.get(d) for d in case["expected"]} - {None}
        for mode in MODES:
            started = time.perf_counter()
            body = service.investigate(
                case["question"], mode="content", max_results=5,
                retrieval_mode=mode,
            )
            elapsed = time.perf_counter() - started

            shown = body["content_evidence"]
            rejected = body["retrieved_but_irrelevant"]
            every = shown + rejected
            doc_hit = any(e["document_id"] in want for e in every)
            expected_items = [e for e in shown if e["document_id"] in want]
            relevant = bool(shown) and contains_any(
                " ".join(e["passage"] for e in shown), SUBJECT_TOKENS[qid]
            )
            gold = bool(expected_items) and contains_any(
                " ".join(e["passage"] for e in expected_items),
                GOLD_FACT_TOKENS[qid],
            )
            quotes_ok = True
            for item in shown:
                found = graph.query(
                    "MATCH (c:Chunk {id:$id}) RETURN c.text",
                    {"id": item["chunk_id"]},
                ).result_set
                if not found or item["passage"] not in found[0][0]:
                    quotes_ok = False
            abstained = body["answer_status"] in (
                "abstained", "insufficient_evidence"
            )
            rows.append({
                "question_id": qid, "mode": mode,
                "expected_document_retrieved": doc_hit,
                "relevant_passage": relevant,
                "gold_fact_supported": gold,
                "quote_integrity": quotes_ok,
                "abstained": abstained,
                "abstained_appropriately": abstained == (not gold),
                "answer_status": body["answer_status"],
                "retrieval_outcome": body["retrieval_outcome"],
                "shown": len(shown), "rejected": len(rejected),
                "latency_s": round(elapsed, 2),
                "failed": bool(
                    (body["retrieval_metadata"].get("content_diagnostics") or {})
                    .get(mode, {}).get("error")
                ),
                "top_document": shown[0]["document_id"] if shown else None,
            })

    def mark(v):
        return "yes" if v else "no"

    print(f"{'question':10}{'mode':9}{'doc':5}{'relevant':10}{'gold':6}"
          f"{'quote':7}{'abstain-ok':12}{'lat':7}{'status':22}")
    print("-" * 96)
    for row in rows:
        print(
            f"{row['question_id']:10}{row['mode']:9}"
            f"{mark(row['expected_document_retrieved']):5}"
            f"{mark(row['relevant_passage']):10}"
            f"{mark(row['gold_fact_supported']):6}"
            f"{mark(row['quote_integrity']):7}"
            f"{mark(row['abstained_appropriately']):12}"
            f"{row['latency_s']:<7}{row['answer_status']:22}"
        )

    print("\n" + "=" * 96)
    print("Per-mode metrics")
    print("=" * 96)
    print(f"{'metric':32}" + "".join(f"{m:>14}" for m in MODES))
    print("-" * 96)
    total = len(QUESTION_IDS)
    summary = {}
    for key, label in [
        ("expected_document_retrieved", "document recall"),
        ("relevant_passage", "passage relevance"),
        ("gold_fact_supported", "answer-bearing evidence"),
        ("quote_integrity", "quote integrity"),
        ("abstained_appropriately", "abstention quality"),
        ("failed", "retrieval failures"),
    ]:
        line = f"{label:32}"
        for mode in MODES:
            count = sum(r[key] for r in rows if r["mode"] == mode)
            summary.setdefault(mode, {})[key] = count
            line += f"{str(count) + '/' + str(total):>14}"
        print(line)

    line = f"{'mean latency (s)':32}"
    for mode in MODES:
        values = [r["latency_s"] for r in rows if r["mode"] == mode]
        mean = sum(values) / max(len(values), 1)
        summary[mode]["mean_latency_s"] = round(mean, 2)
        line += f"{mean:>14.2f}"
    print(line)

    # Disagreements, for manual adjudication.
    print("\n" + "=" * 96)
    print("Disagreements between modes (adjudicate by hand)")
    print("=" * 96)
    disagreements = []
    for qid in QUESTION_IDS:
        per_mode = {r["mode"]: r for r in rows if r["question_id"] == qid}
        golds = {m: per_mode[m]["gold_fact_supported"] for m in MODES}
        docs = {m: per_mode[m]["expected_document_retrieved"] for m in MODES}
        if len(set(golds.values())) > 1 or len(set(docs.values())) > 1:
            disagreements.append({"question_id": qid, "gold": golds, "doc": docs})
            print(f"\n  {qid}")
            print(f"    document retrieved : {docs}")
            print(f"    gold fact supported: {golds}")
            for mode in MODES:
                print(f"    {mode:8} top doc: "
                      f"{str(per_mode[mode]['top_document'])[-26:]}  "
                      f"status={per_mode[mode]['answer_status']}")
    if not disagreements:
        print("  none — all three modes agree on every question")

    # Decision gate.
    print("\n" + "=" * 96)
    print("Decision gate")
    print("=" * 96)
    base = summary["lexical"]
    verdict_lines = []
    for mode in ("vector", "hybrid"):
        candidate = summary[mode]
        better_answers = (
            candidate["gold_fact_supported"] > base["gold_fact_supported"]
        )
        no_worse_abstention = (
            candidate["abstained_appropriately"]
            >= base["abstained_appropriately"]
        )
        verdict = (
            "would justify becoming default"
            if better_answers and no_worse_abstention
            else "does NOT justify changing the default"
        )
        verdict_lines.append({"mode": mode, "verdict": verdict,
                              "better_answer_bearing": better_answers,
                              "abstention_not_worse": no_worse_abstention})
        print(f"  {mode:8} answer-bearing "
              f"{candidate['gold_fact_supported']}/{total} vs lexical "
              f"{base['gold_fact_supported']}/{total}; abstention "
              f"{candidate['abstained_appropriately']}/{total} vs "
              f"{base['abstained_appropriately']}/{total}")
        print(f"           -> {verdict}")
    print("\n  Default remains 'lexical' unless the owner approves a change.")

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(
            json.dumps({"per_question": rows, "per_mode": summary,
                        "disagreements": disagreements,
                        "decision_gate": verdict_lines,
                        "default_mode": "lexical"},
                       indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        print(f"\nWritten to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
