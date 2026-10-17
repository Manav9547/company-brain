"""Run both extractors over the same documents and compare. Task C.

The SDK's default ``GraphExtraction`` and the quote-first
``EvidenceExtraction`` are run on identical source text, in two
separate experimental graphs, so neither can see the other's writes.

Both are then scored by the same deterministic validator. Extraction
is non-deterministic, so counts describe this run and are reported
with explicit numerators and denominators rather than as rates.

    python scripts/compare_extractors.py --dry-run
    python scripts/compare_extractors.py --limit 5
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
from relationship_evidence import build_evidence  # noqa: E402
from relationship_evidence_store import PROTECTED_GRAPHS  # noqa: E402
from sentence_evidence_fallback import find_sentence_evidence  # noqa: E402

PILOT_MANIFEST = (
    PROJECT_ROOT / "reports" / "phase-g2-dependency-pilot-manifest.json")
# Base output path. A suffixed run writes beside it rather than over
# it: reports/phase-g2-dependency-pilot.json is the frozen Phase C
# result AND the source of the already-evaluated document list, so
# overwriting it would destroy both.
OUT_BASE = PROJECT_ROOT / "reports" / "phase-g2-dependency-pilot"

QUOTE_FIRST_GRAPH = "CompanyBrainG23Pilot"
DEFAULT_GRAPH = "CompanyBrainG23Baseline"

# Documents already evaluated, read from the completed pilot report so
# the remaining set is derived rather than hand-listed.
COMPLETED_REPORT = (
    PROJECT_ROOT / "reports" / "phase-g2-dependency-pilot.json")

AMBIGUOUS_NAMES = frozenset({
    "Redwood Inference", "Redwood", "Dedicated", "Hosted", "Private"})
DEPENDENCY_PREDICATES = {"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}


def protected_snapshot() -> dict:
    from retrieval import GraphRetriever
    out = {}
    for name in ("CompanyBrainSmokeTest", "CompanyBrainBenchmark"):
        g = GraphRetriever(graph_name=name).connect()
        out[name] = {
            "nodes": g.query("MATCH (n) RETURN count(n)").result_set[0][0],
            "edges": g.query("MATCH ()-[r]->() RETURN count(r)").result_set[0][0],
        }
    return out


def graph_counts(name: str) -> dict:
    """Read the graph directly. SDK write counters are not evidence."""
    from retrieval import GraphRetriever
    g = GraphRetriever(graph_name=name).connect()
    return {
        "documents": g.query("MATCH (d:Document) RETURN count(d)").result_set[0][0],
        "chunks": g.query("MATCH (c:Chunk) RETURN count(c)").result_set[0][0],
        "entities": g.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0],
        "relates": g.query(
            "MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
    }


def grade_rows(rows: list[dict]) -> dict:
    """Score a list of {subject, object, predicate, quote, chunk_text}."""
    records = []
    for row in rows:
        records.append(build_evidence(
            chunk_id=row["chunk_id"], chunk_text=row["chunk_text"],
            document_id=row.get("document_id", ""), quote=row["quote"],
            subject_id=row["subject"].strip().lower().replace(" ", "_"),
            subject_name=row["subject"],
            object_id=row["object"].strip().lower().replace(" ", "_"),
            object_name=row["object"], predicate=row["predicate"],
            ambiguous_names=AMBIGUOUS_NAMES))
    return {
        "graded": len(records),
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
        "strong_impact_eligible": sum(
            1 for r in records if r.strong_impact_eligible),
        "dependency_predicate_rows": sum(
            1 for r in records if r.predicate in DEPENDENCY_PREDICATES),
    }


async def run_quote_first(records, config, graph_name, concurrency=1):
    from graphrag_sdk import ConnectionConfig, GraphRAG, LiteLLM, LiteLLMEmbedder

    llm = LiteLLM(model=config.llm_model, api_key=config.llm_api_key)
    embedder = LiteLLMEmbedder(
        model=config.embedding_model, api_key=config.llm_api_key,
        dimensions=config.embedding_dimension)
    # Concurrency 1 by default: the first seven-document run lost 35
    # of 86 chunks to Gemini free-tier rate limiting at concurrency 2.
    strategy = EvidenceExtraction(llm, model_name=config.llm_model,
                                  max_concurrency=concurrency)
    graph = GraphRAG(
        connection=ConnectionConfig(
            host=config.falkordb_host, port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password, graph_name=graph_name),
        llm=llm, embedder=embedder, ontology=build_g2_ontology(),
        embedding_dimension=config.embedding_dimension)

    started = time.perf_counter()
    failures = []
    async with graph:
        for record in records:
            try:
                await graph.update(text=to_ingest_text(record),
                                   document_id=record.document_id,
                                   extractor=strategy, if_missing="ingest")
            except Exception as exc:  # noqa: BLE001
                failures.append((record.doc_id, f"{type(exc).__name__}: {exc}"))
    elapsed = time.perf_counter() - started

    rows = []
    for occ in strategy.occurrences:
        rows.append({
            "chunk_id": occ.chunk_id,
            "chunk_text": strategy.chunk_texts.get(occ.chunk_id, occ.chunk_text),
            "quote": occ.raw_quote, "subject": occ.raw_subject,
            "object": occ.raw_object, "predicate": occ.raw_predicate,
            "quote_exact": occ.quote_exact,
        })
    return rows, strategy, elapsed, failures


async def run_default(records, config, graph_name):
    """The SDK's own GraphExtraction, via its default extractor path."""
    from graphrag_sdk import ConnectionConfig, GraphRAG, LiteLLM, LiteLLMEmbedder

    llm = LiteLLM(model=config.llm_model, api_key=config.llm_api_key)
    embedder = LiteLLMEmbedder(
        model=config.embedding_model, api_key=config.llm_api_key,
        dimensions=config.embedding_dimension)
    graph = GraphRAG(
        connection=ConnectionConfig(
            host=config.falkordb_host, port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password, graph_name=graph_name),
        llm=llm, embedder=embedder, ontology=build_g2_ontology(),
        embedding_dimension=config.embedding_dimension)

    started = time.perf_counter()
    failures = []
    async with graph:
        for record in records:
            try:
                # No extractor= argument: the SDK builds its default.
                await graph.update(text=to_ingest_text(record),
                                   document_id=record.document_id,
                                   if_missing="ingest")
            except Exception as exc:  # noqa: BLE001
                failures.append((record.doc_id, f"{type(exc).__name__}: {exc}"))
    elapsed = time.perf_counter() - started

    # Read what it actually wrote; its edges carry no source quote.
    from retrieval import GraphRetriever
    g = GraphRetriever(graph_name=graph_name).connect()
    edge_rows = g.query(
        "MATCH (s:__Entity__)-[r:RELATES]->(t:__Entity__) "
        "OPTIONAL MATCH (s)-[:MENTIONED_IN]->(c:Chunk)<-[:MENTIONED_IN]-(t) "
        "RETURN s.name, r.rel_type, t.name, r.fact, "
        "collect(DISTINCT {id: c.id, text: c.text})[0..1]").result_set

    rows = []
    for subject, predicate, obj, fact, chunks in edge_rows:
        chunk = (chunks or [{}])[0] or {}
        text = chunk.get("text") or ""
        # The default extractor supplies no quote. Its best available
        # evidence is the shared chunk, so the fallback is used to give
        # it the strongest sentence that chunk offers -- a deliberately
        # generous reading.
        quote = ""
        if text:
            found = find_sentence_evidence(text, subject, obj, predicate or "")
            if found.found:
                quote = found.selected.text
        rows.append({
            "chunk_id": chunk.get("id") or "", "chunk_text": text,
            "quote": quote, "subject": subject or "", "object": obj or "",
            "predicate": predicate or "", "fact": fact or "",
            "fact_is_verbatim": bool(fact and text and fact in text),
        })
    return rows, elapsed, failures


async def main_async(args) -> int:
    config = load_config()
    manifest = json.loads(PILOT_MANIFEST.read_text(encoding="utf-8"))
    wanted = [d["doc_id"] for d in manifest["documents"]]
    if args.remaining:
        completed = {d["doc_id"] for d in json.loads(
            COMPLETED_REPORT.read_text(encoding="utf-8"))["documents"]}
        overlap = [d for d in wanted if d in completed]
        wanted = [d for d in wanted if d not in completed]
        print(f"  excluding {len(overlap)} already-evaluated document(s); "
              f"{len(wanted)} remain of {len(wanted) + len(overlap)}")
        assert len(wanted) + len(overlap) == len(manifest["documents"]), (
            "document split does not reconstruct the manifest")
    if args.limit:
        wanted = wanted[: args.limit]

    all_records = records_from_manifest(Manifest.read(MANIFEST_PATH))
    records = [r for r in all_records if r.doc_id in wanted]

    print("Phase G2.3 Task C - extractor comparison")
    print(f"  documents      {len(records)} of "
          f"{len(manifest['documents'])} in the manifest")
    quote_graph = QUOTE_FIRST_GRAPH + args.suffix
    default_graph = DEFAULT_GRAPH + args.suffix
    print(f"  quote-first    {quote_graph}")
    print(f"  default (SDK)  {default_graph}")
    print(f"  model          {config.llm_model}")
    for r in records:
        print(f"    {r.source_type:11s} {r.doc_id[:26]} {r.title[:44]}")

    for name in (quote_graph, default_graph):
        if name in PROTECTED_GRAPHS:
            print(f"  FAIL - {name} is protected")
            return 1

    before = protected_snapshot()
    print(f"\n  protected before {before}")
    if args.dry_run:
        print("\n--dry-run: no LLM calls, no writes.")
        return 0

    qf_rows, strategy, qf_time, qf_fail = await run_quote_first(
        records, config, quote_graph, concurrency=args.concurrency)
    print(f"\nquote-first: {len(qf_rows)} occurrences from "
          f"{len(strategy.chunk_texts)} chunks in {qf_time:.0f}s")

    df_rows, df_time, df_fail = await run_default(
        records, config, default_graph)
    print(f"default    : {len(df_rows)} edges in {df_time:.0f}s")

    after = protected_snapshot()
    summary = {
        "phase": "G2.3",
        "task": "C - controlled extractor comparison",
        "run_at": date.today().isoformat(),
        "sdk_version": __import__("graphrag_sdk").__version__,
        "model": config.llm_model,
        "embedding_model": config.embedding_model,
        "prompt_version": PROMPT_VERSION,
        "ontology": "build_g2_ontology() for both arms",
        "chunking": "SDK default SentenceTokenCapChunking",
        "documents": [
            {"doc_id": r.doc_id, "source_type": r.source_type,
             "title": r.title} for r in records],
        "document_count": len(records),
        "note_on_denominators": (
            "The two arms are not directly comparable row for row. The "
            "quote-first arm yields one row per extracted occurrence; the "
            "default arm yields one row per merged RELATES edge, because "
            "its writer keeps no occurrence-level record. Denominators "
            "are stated separately for each."),
        "quote_first": {
            "graph": quote_graph,
            "chunks_processed": len(strategy.chunk_texts),
            "chunks_failed_at_api": len(strategy.failed_chunks),
            "occurrences": len(qf_rows),
            "quotes_exact": sum(1 for r in qf_rows if r["quote_exact"]),
            "elapsed_seconds": round(qf_time, 1),
            "ingest_failures": qf_fail,
            "graph_counts_read_back": graph_counts(quote_graph),
            "validation": grade_rows(qf_rows),
        },
        "default_extractor": {
            "graph": default_graph,
            "merged_edges": len(df_rows),
            "facts_verbatim_in_chunk": sum(
                1 for r in df_rows if r.get("fact_is_verbatim")),
            "edges_with_recoverable_sentence": sum(
                1 for r in df_rows if r["quote"]),
            "elapsed_seconds": round(df_time, 1),
            "ingest_failures": df_fail,
            "graph_counts_read_back": graph_counts(default_graph),
            "validation": grade_rows(df_rows),
            "evidence_note": (
                "The default extractor records no source quote. To avoid "
                "scoring it on absent evidence, the local sentence "
                "fallback supplied the strongest sentence from a chunk "
                "naming both endpoints -- a deliberately generous "
                "reading of its output."),
        },
        "protected_graphs": {
            "before": before, "after": after,
            "unchanged": before == after},
        "caveats": [
            "Extraction is non-deterministic; one run is not a rate.",
            "Both arms are scored by the same validator, whose gold-set "
            "calibration is reported in phase-g2-gold-evaluation.json.",
            "SDK write counters were not used; graph counts are read back.",
        ],
    }

    out_path = OUT_BASE.with_name(
        OUT_BASE.name + (args.suffix.lower() and f"-{args.suffix.lower()}")
        + ".json")
    if out_path.exists() and not args.overwrite:
        print(f"\n  REFUSING to overwrite {out_path}; pass --overwrite",
              file=sys.stderr)
        return 1
    out_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    printable = {k: v for k, v in summary.items() if k != "documents"}
    print("\n" + json.dumps(printable, indent=2)[:3000])
    print(f"\nwritten: {out_path}")
    return 0 if summary["protected_graphs"]["unchanged"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=None,
                        help="cap the number of documents used")
    parser.add_argument("--remaining", action="store_true",
                        help="use only documents not already evaluated")
    parser.add_argument("--suffix", default="",
                        help="suffix for graph names, to keep runs apart")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--concurrency", type=int, default=1,
                        help="LLM concurrency for the quote-first arm")
    parser.add_argument("--overwrite", action="store_true",
                        help="allow replacing an existing report")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
