"""Grade every RELATES edge in the benchmark graph. Read-only.

Writes an append-only sidecar ledger plus a summary. The graph is
never mutated: Phase G records judgements beside the data, it does
not promote, delete, or rewrite edges. Nothing here marks an edge
human-reviewed -- every verdict is machine-produced.

    python scripts/evaluate_relationships.py
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from relationship_validator import (  # noqa: E402
    ValidationStatus,
    has_cue,
    has_cue_between,
    mentions,
    validate_with_fallback,
)
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

DEPENDENCY_PREDICATES = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}
# Reuse the pipeline splitter, so the evaluation sees exactly the
# sentences the live retrieval path sees.
from content_retrieval import _SENTENCE_SPLIT as SENTENCE_SPLIT  # noqa: E402

LEDGER = PROJECT_ROOT / "reports" / "phase-g-relationship-ledger.jsonl"
SUMMARY = PROJECT_ROOT / "reports" / "phase-g-relationship-evaluation.json"


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENTENCE_SPLIT.split(text or "") if s.strip()]


def best_sentence(chunks, source_name, target_name, predicate=""):
    """The strongest candidate sentence across an edge's shared chunks.

    Every edge gets its best shot, so that a valid relationship is
    not graded unsupported merely because some other sentence also
    named both entities. Preference order:

    1. names both endpoints with a cue *between* them -- the only
       arrangement that states a directed relation
    2. names both endpoints and carries a cue somewhere
    3. names both endpoints
    4. names either

    Ordering matters. Taking the first cue-bearing sentence instead of
    the best one downgraded a valid edge: several sentences named both
    'indexer' and 'origin-mapper', and the one that actually says
    "indexer changed to call origin-mapper" was never reached.

    Returns the sentence and its chunk, so each verdict stays
    traceable to a source location.
    """
    between, cued, both, single = None, None, None, None
    for chunk in chunks:
        for sentence in sentences(chunk.get("text", "")):
            has_source = mentions(sentence, source_name)
            has_target = mentions(sentence, target_name)
            if has_source and has_target:
                if between is None and has_cue_between(
                    sentence, source_name, target_name, predicate
                ):
                    between = (sentence, chunk)
                if cued is None and has_cue(sentence, predicate):
                    cued = (sentence, chunk)
                if both is None or len(sentence) < len(both[0]):
                    both = (sentence, chunk)
            elif (has_source or has_target) and single is None:
                single = (sentence, chunk)
    return between or cued or both or single or (None, {})


def evaluate(graph_name: str | None = None) -> dict:
    api = GraphRetriever(graph_name=graph_name)
    api.connect()

    ambiguous = {a["name"] for a in api.ambiguities()}
    edges = api.all_relationships()

    records, statuses, by_predicate = [], Counter(), {}
    for edge in edges:
        source, target = edge["source"], edge["target"]
        sentence, chunk = best_sentence(
            edge["shared_chunks"], source["name"], target["name"],
            edge["rel_type"] or "")

        result = validate_with_fallback(
            source_name=source["name"], target_name=target["name"],
            predicate=edge["rel_type"] or "", sentence=sentence,
            source_id=source["id"], target_id=target["id"],
            source_type=source["type"], target_type=target["type"],
            document_id=chunk.get("document_id"),
            chunk_id=chunk.get("chunk_id"),
            ambiguous_names=ambiguous,
        )

        record = result.to_dict()
        record["edge_id"] = (
            f"{source['id']}|{edge['rel_type']}|{target['id']}")
        record["extracted_fact"] = edge["fact"]
        record["fact_is_verbatim_span"] = bool(
            edge["fact"] and any(
                edge["fact"] in (c.get("text") or "")
                for c in edge["shared_chunks"]))
        record["shared_chunk_count"] = len(edge["shared_chunks"])
        record["is_dependency_predicate"] = (
            edge["rel_type"] in DEPENDENCY_PREDICATES)
        record["evaluated_at"] = date.today().isoformat()
        record["evaluator"] = "relationship_validator (machine, not human)"
        record["graph_mutated"] = False
        records.append(record)

        statuses[result.verification_status] += 1
        bucket = by_predicate.setdefault(
            edge["rel_type"] or "(none)", Counter())
        bucket[result.verification_status] += 1

    dependency = [r for r in records if r["is_dependency_predicate"]]
    eligible = [r for r in records if r["eligible_for_strong_impact"]]

    summary = {
        "phase": "G",
        "evaluated_at": date.today().isoformat(),
        "graph": graph_name or api.graph_name,
        "method": (
            "Deterministic lexical validation of each edge against the "
            "best candidate sentence drawn from chunks naming both "
            "endpoints. No LLM, no graph mutation, no human review."
        ),
        "total_relationships": len(records),
        "verification_status_counts": dict(statuses),
        "by_predicate": {k: dict(v) for k, v in by_predicate.items()},
        "dependency_predicate_edges": len(dependency),
        "dependency_edges_supported": sum(
            1 for r in dependency if r["eligible_for_strong_impact"]),
        "eligible_for_strong_impact": len(eligible),
        "facts_that_are_verbatim_spans": sum(
            1 for r in records if r["fact_is_verbatim_span"]),
        "edges_with_no_shared_chunk": sum(
            1 for r in records if r["shared_chunk_count"] == 0),
        "caveats": [
            "A status other than supported_by_evidence means the "
            "relationship is NOT established by the sentence examined. "
            "It is not a finding that the relationship is false.",
            "supported_by_evidence is a machine verdict against one "
            "sentence. It is not a human review and does not promote "
            "any edge to source_supported.",
            "Evidence split across sentences is graded as unestablished; "
            "recall is traded for precision deliberately.",
        ],
    }
    return {"summary": summary, "records": records}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--graph", default=None)
    parser.add_argument("--print-only", action="store_true")
    args = parser.parse_args()

    try:
        result = evaluate(args.graph)
    except GraphUnavailable as exc:
        print(f"graph unavailable: {exc}", file=sys.stderr)
        return 2

    summary = result["summary"]
    print(json.dumps(summary, indent=2))
    if args.print_only:
        return 0

    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with LEDGER.open("a", encoding="utf-8") as handle:
        for record in result["records"]:
            handle.write(json.dumps(record) + "\n")
    SUMMARY.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nledger appended: {LEDGER}\nsummary written: {SUMMARY}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
