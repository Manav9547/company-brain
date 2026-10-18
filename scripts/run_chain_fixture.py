"""Ingest the SYNTHETIC fixture and test a multi-hop chain end to end.

Everything here concerns `data/fixtures/synthetic-dependency-fixture.md`,
which is fictional and labelled as such in its own first line. Results
from this graph are **never** findings about real company systems.

Why a fixture at all: the real corpus *does* contain a two-edge chain
("new step in release pipeline to call origin-mapper", "minimal
privileges for origin-mapper to query job metadata APIs"), but
re-extracting that document produced only one directional technical
edge and collapsed the rest to RELATED_TO. The blocker is extraction
recall, not the corpus. The fixture isolates the rest of the pipeline
from that, so traversal, evidence attachment and the negative controls
can be tested on a chain that is definitely present.

Writes only to CompanyBrainChainFixture. No extraction rule, validator
or eligibility policy is changed.

    python scripts/run_chain_fixture.py --dry-run
    python scripts/run_chain_fixture.py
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
from evidence_extraction_strategy import (  # noqa: E402
    PROMPT_VERSION,
    EvidenceExtraction,
    build_g2_ontology,
)
from relationship_evidence_store import PROTECTED_GRAPHS  # noqa: E402

GRAPH = "CompanyBrainChainFixture"
FIXTURE = PROJECT_ROOT / "data" / "fixtures" / "synthetic-dependency-fixture.md"
DOCUMENT_ID = "synthetic:fixture:payments-platform-topology"
OUT = PROJECT_ROOT / "reports" / "chain-fixture-result.json"

# What the source actually states, for checking the run against the
# document rather than against the graph's own output.
EXPECTED_CHAIN = [("Checkout API", "Ledger Service"),
                  ("Ledger Service", "Vault Keystore")]
NEGATIVE_CONTROLS = {
    "path_prefix_not_subject": ("Checkout API", "Vault Keystore"),
    "negated": ("Checkout API", "Reporting Warehouse"),
    "hypothetical": ("Ledger Service", "Stream Bus"),
    "procurement": ("Vault Keystore", "CloudSecure Marketplace"),
}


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
    if GRAPH in PROTECTED_GRAPHS:
        print(f"{GRAPH} is protected", file=sys.stderr)
        return 1
    if not FIXTURE.exists():
        print(f"missing fixture {FIXTURE}", file=sys.stderr)
        return 2
    text = FIXTURE.read_text(encoding="utf-8")

    print("SYNTHETIC FIXTURE RUN — results are not real-corpus findings")
    print(f"  graph    {GRAPH}")
    print(f"  fixture  {FIXTURE.relative_to(PROJECT_ROOT)}")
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
        await graph.update(text=text, document_id=DOCUMENT_ID,
                           extractor=strategy, if_missing="ingest")

    from retrieval import GraphRetriever
    g = GraphRetriever(graph_name=GRAPH).connect()
    counts = {
        "documents": g.query("MATCH (d:Document) RETURN count(d)").result_set[0][0],
        "chunks": g.query("MATCH (c:Chunk) RETURN count(c)").result_set[0][0],
        "entities": g.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0],
        "relates": g.query("MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
    }

    # Read every edge back from the graph, with its persisted quote and
    # the chunk text, so each quote can be re-verified against stored
    # source rather than trusted from the extractor's own output.
    rows = g.query(
        "MATCH (s:__Entity__)-[r:RELATES]->(t:__Entity__) "
        "OPTIONAL MATCH (c:Chunk {id: r.quote_chunk_id}) "
        "RETURN s.name, s.type, r.rel_type, t.name, t.type, "
        "r.source_quote, c.text, r.quote_chunk_id"
    ).result_set

    edges = []
    for s, stype, pred, t, ttype, quote, chunk_text, chunk_id in rows:
        edges.append({
            "subject": s, "subject_type": stype, "predicate": pred,
            "object": t, "object_type": ttype,
            "quote": quote, "chunk_id": chunk_id,
            "quote_verbatim_in_stored_chunk": bool(
                quote and chunk_text and quote in chunk_text),
            "quote_verbatim_in_fixture_file": bool(quote and quote in text),
        })

    after = protected_snapshot()
    summary = {
        "run_at": date.today().isoformat(),
        "data_provenance": "SYNTHETIC FIXTURE — fictional, not real corpus",
        "graph": GRAPH,
        "document_id": DOCUMENT_ID,
        "model": config.llm_model,
        "prompt_version": PROMPT_VERSION,
        "chunks_processed": len(strategy.chunk_texts),
        "chunks_failed_at_api": len(strategy.failed_chunks),
        "occurrences": len(strategy.occurrences),
        "quotes_exact": sum(1 for o in strategy.occurrences if o.quote_exact),
        "graph_counts_read_back": counts,
        "edges": edges,
        "expected_chain": EXPECTED_CHAIN,
        "negative_controls": NEGATIVE_CONTROLS,
        "protected_graphs": {"before": before, "after": after,
                             "unchanged": before == after},
    }
    OUT.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    print(f"\n  chunks {counts['chunks']} | entities {counts['entities']} "
          f"| RELATES {counts['relates']}")
    print(f"  occurrences {summary['occurrences']} | exact "
          f"{summary['quotes_exact']} | api failures "
          f"{summary['chunks_failed_at_api']}")
    print(f"  protected unchanged: {summary['protected_graphs']['unchanged']}")
    print(f"\n  {len(edges)} edges written:")
    for e in edges:
        flag = "" if e["quote_verbatim_in_stored_chunk"] else "  [QUOTE NOT IN CHUNK]"
        print(f"    {e['subject']} ({e['subject_type']}) -{e['predicate']}-> "
              f"{e['object']} ({e['object_type']}){flag}")
    print(f"\nwritten: {OUT}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    return asyncio.run(main_async(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
