"""Phase G2.2 live extraction pilot. Writes only to CompanyBrainPhaseG2.

Runs the quote-first extractor through the SDK's supported
``extractor=`` argument on a handful of documents, then measures:

* how often the model's quote is a verbatim substring of its chunk;
* whether an exact quote actually supports the claimed subject,
  predicate, object and direction;
* whether the local sentence fallback recovers evidence the model
  failed to quote, over the *whole* pilot set rather than the cases
  where it happens to work.

Safety: protected graph counts are captured before and after and
compared. The container is never restarted or recreated -- it has no
mounted volume, so a rebuild would destroy the protected graphs.

    python scripts/run_g2_live_pilot.py --dry-run   # no LLM, no writes
    python scripts/run_g2_live_pilot.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import load_config  # noqa: E402
from benchmark_adapter import (  # noqa: E402
    MANIFEST_PATH,
    Manifest,
    records_from_manifest,
    to_ingest_text,
)
from evidence_extraction_strategy import (  # noqa: E402
    PROMPT_VERSION,
    EvidenceExtraction,
    build_g2_ontology,
)
from relationship_evidence import EvidenceStatus, build_evidence  # noqa: E402
from relationship_evidence_store import (  # noqa: E402
    G2_GRAPH,
    PROTECTED_GRAPHS,
    EvidenceStore,
)
from sentence_evidence_fallback import find_sentence_evidence  # noqa: E402

# A graph of its own, not the fixture graph. ``update()`` skips a
# document whose content hash is unchanged, so re-running the pilot
# against a graph that already holds these documents extracts nothing
# (measured: 4 documents, 0 chunks, 4.2s). A separate graph also
# preserves the deterministic G2 fixtures instead of resetting them.
G2_LIVE_GRAPH = "CompanyBrainPhaseG2Live3"

REPORT = PROJECT_ROOT / "reports" / "phase-g2-live-pilot.json"
LEDGER = PROJECT_ROOT / "reports" / "phase-g2-live-evidence-ledger.jsonl"

# Four documents, each chosen for a property the pilot must exercise.
PILOT_DOCS = {
    "dsid_5d54f5f89bbc48a5b06b8ad2d1e3e0d5": (
        "explicit dependency and call language, plus entity names that "
        "also appear inside file paths (the Phase G false positive)"),
    "dsid_9c8cb10d65324c03a8ededbd98c1b058": (
        "Redwood API and Redwood Inference together; Redwood Inference "
        "is cross-type ambiguous in the benchmark graph"),
    "dsid_dd0fe40a2c71489793d566e46e95bb93": (
        "short operational SOP naming Hosted, Dedicated and Private as "
        "deployment tiers; membership rather than dependency"),
    "dsid_3c9fe2220c204f13b878b16bd2b8e8e": (
        "procurement through AWS Marketplace, which must not become a "
        "runtime dependency"),
}

# Cross-type ambiguous names carried over from the benchmark graph.
AMBIGUOUS_NAMES = frozenset({"Redwood Inference", "Redwood", "Dedicated"})


def resolve_pilot_records(records, wanted):
    """Match requested doc ids against the manifest, tolerating prefixes."""
    chosen, missing = [], []
    for doc_id in wanted:
        hit = next(
            (r for r in records
             if r.doc_id == doc_id or r.doc_id.startswith(doc_id[:24])),
            None)
        (chosen.append(hit) if hit else missing.append(doc_id))
    return chosen, missing


def protected_snapshot() -> dict:
    from retrieval import GraphRetriever
    out = {}
    for name in ("CompanyBrainSmokeTest", "CompanyBrainBenchmark"):
        g = GraphRetriever(graph_name=name).connect()
        out[name] = {
            "nodes": g.query("MATCH (n) RETURN count(n)").result_set[0][0],
            "edges": g.query("MATCH ()-[r]->() RETURN count(r)").result_set[0][0],
            "relates": g.query(
                "MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
        }
    return out


def document_ids_for_chunks(store: EvidenceStore, chunk_ids) -> dict:
    """Map chunk -> document using the verified Document-[:PART_OF]->Chunk."""
    if not chunk_ids:
        return {}
    rows = store.connect().query(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk) WHERE c.id IN $ids "
        "RETURN c.id, d.id", {"ids": list(chunk_ids)}).result_set
    return {chunk: doc for chunk, doc in rows}


def grade(occurrence, document_id, chunk_text, source):
    """Build an evidence record for one occurrence from one quote source."""
    return build_evidence(
        chunk_id=occurrence.chunk_id, chunk_text=chunk_text,
        document_id=document_id or "",
        quote=source, subject_id=occurrence.subject_entity_id,
        subject_name=occurrence.raw_subject,
        subject_type=occurrence.subject_type,
        object_id=occurrence.object_entity_id,
        object_name=occurrence.raw_object,
        object_type=occurrence.object_type,
        predicate=occurrence.raw_predicate,
        ambiguous_names=AMBIGUOUS_NAMES,
        extraction_model=occurrence.extraction_model)


def dimension_counts(records) -> dict:
    return {
        "quote_status": dict(Counter(r.quote_status for r in records)),
        "endpoint_binding": dict(Counter(
            r.endpoint_binding_status for r in records)),
        "predicate_support": dict(Counter(
            r.predicate_support_status for r in records)),
        "direction": dict(Counter(r.direction_status for r in records)),
        "entity_identity": dict(Counter(
            r.entity_identity_status for r in records)),
        "verification_status": dict(Counter(
            r.verification_status for r in records)),
    }


async def run(args) -> int:
    config = load_config()
    manifest = Manifest.read(MANIFEST_PATH)
    all_records = records_from_manifest(manifest)
    records, missing = resolve_pilot_records(all_records, PILOT_DOCS)

    print("Phase G2.2 - live extraction pilot")
    print(f"  graph            {args.graph}")
    print(f"  model            {config.llm_model}")
    print(f"  prompt version   {PROMPT_VERSION}")
    if missing:
        print(f"  WARNING missing from manifest: {missing}")
    if not records:
        print("  FAIL - no pilot documents resolved")
        return 1
    for record in records:
        print(f"  doc  {record.source_type:11s} {record.doc_id[:30]} "
              f"{record.title[:46]}")

    # -- safety gate ---------------------------------------------------
    if args.graph in PROTECTED_GRAPHS:
        print("  FAIL - target graph is protected")
        return 1
    store = EvidenceStore(args.graph)
    before_protected = protected_snapshot()
    existing_evidence = store.count()
    print(f"\n  protected graphs {before_protected}")
    print(f"  existing G2 evidence records preserved: {existing_evidence}")

    if args.dry_run:
        print("\n--dry-run: no LLM calls, no writes.")
        return 0

    from graphrag_sdk import ConnectionConfig, GraphRAG, LiteLLM, LiteLLMEmbedder

    connection = ConnectionConfig(
        host=config.falkordb_host, port=config.falkordb_port,
        username=config.falkordb_username, password=config.falkordb_password,
        graph_name=args.graph)
    llm = LiteLLM(model=config.llm_model, api_key=config.llm_api_key)
    embedder = LiteLLMEmbedder(
        model=config.embedding_model, api_key=config.llm_api_key,
        dimensions=config.embedding_dimension)
    strategy = EvidenceExtraction(
        llm, model_name=config.llm_model, max_concurrency=args.concurrency)

    # The ontology must be passed explicitly. Without it the SDK
    # installs DEFAULT_ENTITY_TYPES and _prune discards every label a
    # custom extractor emits -- measured on the first run as 55 exact
    # quotes reduced to 10 entity nodes and 2 edges.
    graph = GraphRAG(
        connection=connection, llm=llm, embedder=embedder,
        ontology=build_g2_ontology(),
        embedding_dimension=config.embedding_dimension)

    ingested, failures = [], []
    started = time.perf_counter()
    async with graph:
        print(f"\nIngesting {len(records)} documents with the custom extractor...")
        for position, record in enumerate(records, start=1):
            began = time.perf_counter()
            try:
                result = await graph.update(
                    text=to_ingest_text(record),
                    document_id=record.document_id,
                    extractor=strategy,
                    if_missing="ingest")
            except Exception as exc:  # noqa: BLE001
                failures.append((record.doc_id, f"{type(exc).__name__}: {exc}"))
                print(f"  [{position}] {record.doc_id[:24]} FAILED "
                      f"{type(exc).__name__}: {str(exc)[:80]}")
                continue
            ingested.append(record.document_id)
            print(f"  [{position}] {record.doc_id[:24]} "
                  f"nodes={result.nodes_created:<3} "
                  f"rels={result.relationships_created:<3} "
                  f"chunks={result.chunks_indexed:<3} "
                  f"{time.perf_counter() - began:5.1f}s")
    elapsed = time.perf_counter() - started

    occurrences = strategy.occurrences
    chunk_to_doc = document_ids_for_chunks(
        store, {o.chunk_id for o in occurrences})
    print(f"\nExtraction: {len(occurrences)} relationship occurrences from "
          f"{len(strategy.chunk_texts)} chunks in {elapsed:.1f}s")
    if strategy.failed_chunks:
        print(f"  {len(strategy.failed_chunks)} chunk(s) failed at the API; "
              "recorded, not counted as empty")

    # -- grade the model quote, then the fallback, on every occurrence --
    model_records, fallback_records, rows = [], [], []
    for occ in occurrences:
        chunk_text = strategy.chunk_texts.get(occ.chunk_id, occ.chunk_text)
        document_id = chunk_to_doc.get(occ.chunk_id)

        model_record = grade(occ, document_id, chunk_text, occ.raw_quote)
        model_records.append(model_record)

        found = find_sentence_evidence(
            chunk_text, occ.raw_subject, occ.raw_object, occ.raw_predicate)
        fallback_record = None
        if found.found:
            fallback_record = grade(
                occ, document_id, chunk_text, found.selected.text)
            if found.ambiguous:
                fallback_record.verification_status = (
                    EvidenceStatus.AMBIGUOUS.value)
                fallback_record.reasons.append(found.reason)
            fallback_records.append(fallback_record)

        rows.append({
            "chunk_id": occ.chunk_id, "document_id": document_id,
            "subject": occ.raw_subject, "predicate": occ.raw_predicate,
            "object": occ.raw_object,
            "model_quote_exact": occ.quote_exact,
            "model_quote_exact_after_normalisation":
                occ.quote_exact_after_normalisation,
            "model_quote": occ.raw_quote[:240],
            "model_flagged_negated": occ.model_negated,
            "model_flagged_hypothetical": occ.model_hypothetical,
            "model_status": model_record.verification_status,
            "model_strong_impact": model_record.strong_impact_eligible,
            "fallback_found": found.found,
            "fallback_ambiguous": found.ambiguous,
            "fallback_reason": found.reason,
            "fallback_sentence": (
                found.selected.text[:240] if found.found else None),
            "fallback_status": (
                fallback_record.verification_status if fallback_record else None),
            "fallback_strong_impact": bool(
                fallback_record and fallback_record.strong_impact_eligible),
        })

    # -- persist: model-quoted records, then fallback-recovered ones ----
    written = [store.write(r) for r in model_records]
    written += [store.write(r) for r in fallback_records]
    all_records = model_records + fallback_records

    count_once = store.count()
    for record in all_records:
        store.write(record)
    count_twice = store.count()

    readback_ok = sum(
        1 for r in all_records
        if (store.read(r.evidence_id) or {}).get("source_quote") == r.source_quote)

    pairs = Counter(
        (r.subject_entity_id, r.predicate, r.object_entity_id)
        for r in all_records)
    repeated = {f"{s}|{p}|{o}": n for (s, p, o), n in pairs.items() if n > 1}

    after_protected = protected_snapshot()
    exact = [o for o in occurrences if o.quote_exact]

    summary = {
        "phase": "G2.2",
        "run_at": date.today().isoformat(),
        "graph": args.graph,
        "sdk_version": __import__("graphrag_sdk").__version__,
        "model": config.llm_model,
        "embedding_model": config.embedding_model,
        "prompt_version": PROMPT_VERSION,
        "documents": {
            "requested": list(PILOT_DOCS),
            "missing_from_manifest": missing,
            "ingested": ingested,
            "failed": failures,
            "selection_rationale": PILOT_DOCS,
        },
        "extraction": {
            "chunks_processed": len(strategy.chunk_texts),
            "chunks_failed_at_api": len(strategy.failed_chunks),
            "relationships_returned": len(occurrences),
            "quotes_exact_raw": len(exact),
            "quotes_exact_raw_pct": (
                round(100 * len(exact) / len(occurrences), 1)
                if occurrences else None),
            "quotes_empty": sum(1 for o in occurrences if not o.raw_quote),
            "quotes_not_in_chunk": sum(
                1 for o in occurrences if o.raw_quote and not o.quote_exact),
            "quotes_exact_only_after_normalisation": sum(
                1 for o in occurrences if o.quote_exact_after_normalisation),
            "elapsed_seconds": round(elapsed, 1),
        },
        "semantic_model_quote": dimension_counts(model_records),
        "semantic_fallback": dimension_counts(fallback_records),
        "strong_impact": {
            "model_quote_eligible": sum(
                1 for r in model_records if r.strong_impact_eligible),
            "fallback_eligible": sum(
                1 for r in fallback_records if r.strong_impact_eligible),
            "unsupported_admitted": sum(
                1 for r in all_records
                if r.strong_impact_eligible
                and r.quote_status != "valid"),
        },
        "fallback_comparison": {
            "occurrences_total": len(occurrences),
            "model_quote_exact": len(exact),
            "fallback_candidate_found": sum(1 for r in rows if r["fallback_found"]),
            "fallback_no_candidate": sum(
                1 for r in rows if not r["fallback_found"]),
            "fallback_blocked_path_or_heading": sum(
                1 for r in rows
                if not r["fallback_found"] and "path" in r["fallback_reason"]),
            "fallback_ambiguous": sum(
                1 for r in rows if r["fallback_ambiguous"]),
        },
        "persistence": {
            "evidence_records_written": len(all_records),
            "fully_linked": sum(1 for w in written if w["fully_linked"]),
            "read_back_quote_identical": readback_ok,
            "records_before_pilot": existing_evidence,
            "records_after_first_write": count_once,
            "records_after_identical_rewrite": count_twice,
            "idempotent": count_once == count_twice,
            "repeated_logical_pairs": repeated,
            "container_restart_performed": False,
            "durability_note": (
                "Cross-process read-back only. The container has no mounted "
                "volume, so survival across container recreation was NOT "
                "tested and must not be claimed."),
        },
        "protected_graphs": {
            "before": before_protected, "after": after_protected,
            "unchanged": before_protected == after_protected,
        },
        "caveats": [
            "Extraction is non-deterministic; counts describe this run.",
            "No record is human-reviewed; every status is machine-produced.",
            "An exact quote is not proof the predicate or direction is right.",
        ],
        "occurrences": rows,
    }

    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    with LEDGER.open("a", encoding="utf-8") as handle:
        for record in all_records:
            handle.write(json.dumps(record.to_dict()) + "\n")

    printable = {k: v for k, v in summary.items() if k != "occurrences"}
    print("\n" + json.dumps(printable, indent=2))
    print(f"\nreport: {REPORT}\nledger: {LEDGER}")
    if not summary["protected_graphs"]["unchanged"]:
        print("\n  FAIL - a protected graph changed")
        return 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true",
                        help="safety checks only; no LLM calls, no writes")
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--graph", default=G2_LIVE_GRAPH,
                        help="experimental graph to write to")
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
