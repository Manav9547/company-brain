"""Ingest the selected EnterpriseRAG-Bench subset through the GraphRAG SDK.

Same SDK path as Day 1: ``update(..., if_missing="ingest")`` with a
stable, namespaced document id, then one ``finalize()``. No hand-written
graph writes; a record that fails to extract is reported, not faked.

Writes to the **benchmark** graph (``FALKORDB_BENCHMARK_GRAPH_NAME``,
default ``CompanyBrainBenchmark``), never the Day 1 smoke graph. The two
stay separate so synthetic smoke content cannot contaminate benchmark
results and a benchmark rebuild cannot disturb the Day 1 pass.

    python scripts/select_benchmark_subset.py --limit 8
    python scripts/ingest_benchmark.py
    python scripts/ingest_benchmark.py --reset      # rebuild this graph only
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402
from benchmark_adapter import (  # noqa: E402
    MANIFEST_PATH,
    AdapterError,
    Manifest,
    records_from_manifest,
    to_ingest_text,
)
from ingest_smoke_document import assert_no_reserved_attributes  # noqa: E402


def build_benchmark_ontology():
    """Schema for Redwood Inference's internal documents.

    Wider than the Day 1 smoke ontology because the corpus spans
    runbooks, meeting transcripts, pull requests and email threads --
    but still small, and still carrying no attribute named ``name``.
    The Day 1 guard runs over it before it is returned.
    """
    from graphrag_sdk import Attribute, Entity, Ontology, Relation

    entities = [
        Entity(label="Person", description="A named individual"),
        Entity(label="Team", description="A group that owns work or systems"),
        Entity(
            label="Service",
            description="A deployed software service or API surface",
        ),
        Entity(
            label="Component",
            description="A module, endpoint or subsystem inside a service",
        ),
        Entity(label="Project", description="A delivery project or initiative"),
        Entity(
            label="Customer",
            description="An external organisation or account",
        ),
        Entity(
            label="Decision",
            description="A recorded decision, protocol or policy",
            properties=[
                Attribute(name="status", type="STRING",
                          description="Accepted, Proposed, or Superseded"),
            ],
        ),
        Entity(
            label="Incident",
            description="An outage, escalation, bug or operational event",
        ),
    ]

    # Relations are declared WITHOUT patterns, deliberately.
    #
    # In graphrag_sdk 1.4.0 (``_prune_to_ontology``, ingestion/pipeline.py)
    # a relation whose ``patterns`` list is non-empty acts as a whitelist:
    # any extracted edge whose (source_label, target_label) pair is not
    # listed is dropped silently. An empty ``patterns`` list means "no
    # constraint" and every edge of that type survives.
    #
    # A first pilot run declared narrow patterns guessed from the Day 1
    # smoke document. It kept 6 RELATES edges out of several hundred
    # extracted across 8 benchmark documents, pruning true relationships
    # such as (Component, OWNS, Person) and (Person, INVOLVES, Customer)
    # purely because the pair had not been foreseen. Guessing a whitelist
    # before seeing the corpus deletes real evidence.
    #
    # So the type pairs are left open and the observed
    # (source_label, rel_type, target_label) triples are reported by
    # inspect_benchmark_graph.py. Patterns can be tightened later from
    # that measured distribution rather than from imagination.
    relations = [
        Relation(label="DEPENDS_ON", description="Source requires target to function"),
        Relation(label="OWNS", description="Source is accountable for target"),
        Relation(label="AFFECTS", description="Source changes or impacts target"),
        Relation(label="PART_OF_SYSTEM", description="Source is a constituent of target"),
        Relation(label="MEMBER_OF", description="Person belongs to a team"),
        Relation(label="INVOLVES", description="Source concerns or refers to target"),
        Relation(label="RELATED_TO", description="Generic association stated in the source"),
    ]

    ontology = Ontology(entities=entities, relations=relations)
    assert_no_reserved_attributes(ontology)  # Day 1 guard, preserved
    return ontology


async def run(args) -> int:
    print("=" * 68)
    print("Company Brain - Day 2: benchmark subset ingestion")
    print("=" * 68)

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"\n  FAIL - {exc}")
        return 1

    if not args.manifest.exists():
        print(f"\n  FAIL - no manifest at {args.manifest}")
        print("  Run: python scripts/select_benchmark_subset.py --limit 8")
        return 1

    manifest = Manifest.read(args.manifest)
    try:
        records = records_from_manifest(manifest)
    except AdapterError as exc:
        print(f"\n  FAIL - {exc}")
        return 1

    if args.limit:
        records = records[: args.limit]

    graph_name = config.falkordb_benchmark_graph_name

    try:
        import graphrag_sdk
        from graphrag_sdk import ConnectionConfig, GraphRAG, LiteLLM, LiteLLMEmbedder
    except ImportError as exc:
        print(f"\n  FAIL - graphrag_sdk not importable: {exc}")
        return 1

    print(f"\ngraphrag_sdk   {graphrag_sdk.__version__}")
    print(f"Dataset        {manifest.dataset}")
    print(f"Revision       {manifest.revision}")
    print(f"Licence        {manifest.licence}")
    print(f"Graph          {graph_name}  (smoke graph untouched)")
    print(f"Documents      {len(records)}")
    print(f"LLM            {config.llm_model}")
    print(f"Embedder       {config.embedding_model} (dim {config.embedding_dimension})")

    connection = ConnectionConfig(
        host=config.falkordb_host,
        port=config.falkordb_port,
        username=config.falkordb_username,
        password=config.falkordb_password,
        graph_name=graph_name,
    )
    llm = LiteLLM(model=config.llm_model, api_key=config.llm_api_key)
    embedder = LiteLLMEmbedder(
        model=config.embedding_model,
        api_key=config.llm_api_key,
        dimensions=config.embedding_dimension,
    )

    print("\nProbing embedder...")
    try:
        vector = await asyncio.to_thread(embedder.embed_query, "dimension probe")
    except Exception as exc:  # noqa: BLE001
        print(f"  FAIL - embedding call failed: {type(exc).__name__}: {exc}")
        return 1
    if len(vector) != config.embedding_dimension:
        print(
            f"  FAIL - embedder returned {len(vector)} values, index expects "
            f"{config.embedding_dimension}"
        )
        return 1
    print(f"  OK - {len(vector)} values")

    graph = GraphRAG(
        connection=connection,
        llm=llm,
        embedder=embedder,
        ontology=build_benchmark_ontology(),
        embedding_dimension=config.embedding_dimension,
    )

    succeeded: list[str] = []
    failures: list[tuple[str, str]] = []
    started = time.perf_counter()

    async with graph:
        if args.reset:
            print(f"\n--reset: dropping {graph_name} only")
            await graph.delete_all()

        print(f"\nIngesting {len(records)} documents...")
        for position, record in enumerate(records, start=1):
            label = f"[{position}/{len(records)}] {record.source_type}/{record.doc_id[:18]}"
            began = time.perf_counter()
            try:
                result = await graph.update(
                    text=to_ingest_text(record),
                    document_id=record.document_id,
                    if_missing="ingest",
                )
            except Exception as exc:  # noqa: BLE001 - record and continue
                failures.append((record.document_id, f"{type(exc).__name__}: {exc}"))
                print(f"  {label}  FAILED  {type(exc).__name__}: {str(exc)[:70]}")
                continue
            elapsed = time.perf_counter() - began
            succeeded.append(record.document_id)
            print(
                f"  {label}  nodes={result.nodes_created:<3} "
                f"rels={result.relationships_created:<3} "
                f"chunks={result.chunks_indexed:<3} {elapsed:5.1f}s"
            )

        if not succeeded:
            print("\n  FAIL - every document failed; nothing to finalize")
            return 1

        print("\nFinalizing (dedup, entity embeddings, indexes)...")
        final = await graph.finalize()
        stats = await graph.get_statistics()

    elapsed = time.perf_counter() - started

    print("\nFinalize")
    print(f"  entities_deduplicated  {final.entities_deduplicated}")
    print(f"  entities_embedded      {final.entities_embedded}")
    print(f"  relationships_embedded {final.relationships_embedded}")

    print("\nGraph statistics")
    for key, value in stats.items():
        print(f"  {key:<24} {value}")

    print(f"\nIngested {len(succeeded)}/{len(records)} in {elapsed:.1f}s")
    if failures:
        print(f"\nFailures ({len(failures)}):")
        for doc_id, reason in failures:
            print(f"  {doc_id}: {reason[:100]}")

    print("\nResult")
    problems = []
    if not stats.get("mention_edge_count"):
        problems.append("no MENTIONED_IN edges - extraction produced no entities")
    if not stats.get("relates_edge_count"):
        problems.append("no RELATES edges between entities")
    if failures and args.strict:
        problems.append(f"{len(failures)} document(s) failed and --strict was given")

    if problems:
        for problem in problems:
            print(f"  FAIL - {problem}")
        return 1
    print(f"  PASS - {len(succeeded)} documents in {graph_name}")
    print("  Next: python scripts/inspect_benchmark_graph.py")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Ingest the benchmark subset.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST_PATH)
    parser.add_argument("--limit", type=int, help="ingest only the first N records")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="drop the benchmark graph first (this graph only)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="fail the run if any single document fails",
    )
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
