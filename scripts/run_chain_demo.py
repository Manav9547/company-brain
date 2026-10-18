"""Re-extract ONE real corpus document, looking for a multi-hop chain.

The benchmark graph holds two edges pointing *into* Origin-mapper and
none leading out of it, so no multi-hop path exists there. The source
document does support a chain:

    "new step in release pipeline to call origin-mapper"
    "minimal privileges for origin-mapper to query job metadata APIs"

Both are explicit, directional and technical. The default extractor
simply missed the second one.

So this re-runs the existing quote-first pipeline over that single
document into an isolated graph. One document is not full-corpus
ingestion, nothing is written to a protected graph, and no extraction
or validation rule is changed — the point is to find out whether the
existing pipeline can recover a chain the source genuinely contains.

    python scripts/run_chain_demo.py --dry-run
    python scripts/run_chain_demo.py
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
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
from relationship_evidence_store import PROTECTED_GRAPHS  # noqa: E402

GRAPH = "CompanyBrainChainDemoV5"
# The real corpus document containing the candidate chain.
DOC_ID = "dsid_5d54f5f89bbc48a5b06b8dead39729b3"
OUT = PROJECT_ROOT / "reports" / "chain-demo-extraction-v5.json"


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


async def main_async(args) -> int:
    config = load_config()
    records = [r for r in records_from_manifest(Manifest.read(MANIFEST_PATH))
               if r.doc_id == DOC_ID]
    if not records:
        print(f"document {DOC_ID} not in the manifest", file=sys.stderr)
        return 2
    record = records[0]

    if GRAPH in PROTECTED_GRAPHS:
        print(f"{GRAPH} is protected", file=sys.stderr)
        return 1

    print("Chain demo - single real corpus document")
    print(f"  graph    {GRAPH}")
    print(f"  document {record.doc_id}")
    print(f"  title    {record.title}")
    print(f"  source   {record.source_type}")
    print(f"  model    {config.llm_model} | prompt {PROMPT_VERSION}")

    before = protected_snapshot()
    print(f"\n  protected before: {before}")
    if args.dry_run:
        print("\n--dry-run: no LLM calls, no writes.")
        return 0

    from graphrag_sdk import ConnectionConfig, GraphRAG, LiteLLM, LiteLLMEmbedder

    llm = LiteLLM(model=config.llm_model, api_key=config.llm_api_key)
    embedder = LiteLLMEmbedder(
        model=config.embedding_model, api_key=config.llm_api_key,
        dimensions=config.embedding_dimension)
    strategy = EvidenceExtraction(
        llm, model_name=config.llm_model, max_concurrency=1)
    graph = GraphRAG(
        connection=ConnectionConfig(
            host=config.falkordb_host, port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password, graph_name=GRAPH),
        llm=llm, embedder=embedder, ontology=build_g2_ontology(),
        embedding_dimension=config.embedding_dimension)

    async with graph:
        await graph.update(text=to_ingest_text(record),
                           document_id=record.document_id,
                           extractor=strategy, if_missing="ingest")

    after = protected_snapshot()
    from retrieval import GraphRetriever
    g = GraphRetriever(graph_name=GRAPH).connect()
    counts = {
        "documents": g.query("MATCH (d:Document) RETURN count(d)").result_set[0][0],
        "chunks": g.query("MATCH (c:Chunk) RETURN count(c)").result_set[0][0],
        "entities": g.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0],
        "relates": g.query("MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
    }

    edges = g.query(
        "MATCH (s:__Entity__)-[r:RELATES]->(t:__Entity__) "
        "RETURN s.name, s.type, r.rel_type, t.name, t.type, r.source_quote"
    ).result_set

    summary = {
        "run_at": date.today().isoformat(),
        "graph": GRAPH,
        "document_id": record.document_id,
        "document_title": record.title,
        "source_type": record.source_type,
        "model": config.llm_model,
        "prompt_version": PROMPT_VERSION,
        "chunks_processed": len(strategy.chunk_texts),
        "chunks_failed_at_api": len(strategy.failed_chunks),
        "occurrences": len(strategy.occurrences),
        "quotes_exact": sum(1 for o in strategy.occurrences if o.quote_exact),
        "graph_counts_read_back": counts,
        "protected_graphs": {"before": before, "after": after,
                             "unchanged": before == after},
        "edges": [
            {"subject": e[0], "subject_type": e[1], "predicate": e[2],
             "object": e[3], "object_type": e[4], "quote": e[5]}
            for e in edges
        ],
    }
    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"\n  chunks {counts['chunks']} | entities {counts['entities']} "
          f"| RELATES {counts['relates']}")
    print(f"  occurrences {summary['occurrences']} "
          f"| exact quotes {summary['quotes_exact']} "
          f"| api failures {summary['chunks_failed_at_api']}")
    print(f"  protected unchanged: {summary['protected_graphs']['unchanged']}")
    print(f"\n  {len(edges)} edges written:")
    for e in summary["edges"]:
        print(f"    {e['subject']} ({e['subject_type']}) "
              f"-{e['predicate']}-> {e['object']} ({e['object_type']})")
    print(f"\nwritten: {OUT}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
