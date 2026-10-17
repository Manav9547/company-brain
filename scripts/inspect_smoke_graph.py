"""Day 1 check 4 of 4: read back what ingestion actually wrote.

Discovers labels and relationship types from the live graph rather than
assuming them, prints every Cypher query used so a developer can repeat
it in the FalkorDB UI at http://localhost:3000, and fails when the
expected provenance and entity artifacts are absent.

Structural labels produced by graphrag_sdk 1.4.0 (confirmed in
graphrag_sdk/storage/graph_store.py): ``Document`` and ``Chunk`` for
provenance, ``__Entity__`` as an extra label on every extracted entity,
with ``PART_OF``, ``NEXT_CHUNK``, ``MENTIONED_IN`` and ``RELATES`` edges.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402

QUERIES: dict[str, str] = {
    "node labels": "CALL db.labels()",
    "relationship types": "CALL db.relationshipTypes()",
    "node count by label": (
        "MATCH (n) UNWIND labels(n) AS label "
        "RETURN label, count(*) AS nodes ORDER BY nodes DESC"
    ),
    "relationship count by type": (
        "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(*) AS rels "
        "ORDER BY rels DESC"
    ),
    "documents (provenance)": (
        "MATCH (d:Document) RETURN d.id AS id, d.path AS path LIMIT 10"
    ),
    # Direction confirmed against the live graph: the edge runs
    # (Document)-[:PART_OF]->(Chunk), matching _REL_LABEL_HINTS in
    # graphrag_sdk/storage/graph_store.py, not the chunk-to-document
    # direction the name suggests.
    "chunks per document": (
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk) "
        "RETURN d.id AS document, count(c) AS chunks"
    ),
    "extracted entities": (
        "MATCH (e:__Entity__) RETURN e.name AS name, labels(e) AS labels "
        "ORDER BY name LIMIT 25"
    ),
    "entity to entity relationships": (
        "MATCH (a:__Entity__)-[r]->(b:__Entity__) "
        "RETURN a.name AS source, type(r) AS rel, b.name AS target LIMIT 25"
    ),
    # Every extracted edge is physically a RELATES edge; the ontology
    # relation the LLM chose lives in the rel_type property. Queries that
    # care about meaning must filter on r.rel_type, not on the edge type.
    "semantic relation types (rel_type property)": (
        "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__) "
        "RETURN a.name AS source, r.rel_type AS rel_type, b.name AS target "
        "ORDER BY rel_type LIMIT 25"
    ),
    "entity provenance back to document": (
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk)<-[:MENTIONED_IN]-(e:__Entity__) "
        "RETURN e.name AS entity, d.id AS document LIMIT 10"
    ),
}


def run_query(graph, cypher: str):
    """Execute a read query, returning rows or raising with context."""
    return graph.query(cypher).result_set


def main() -> int:
    print("=" * 62)
    print("Company Brain - Day 1 check 4/4: graph inspection")
    print("=" * 62)

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"\n  FAIL - {exc}")
        return 1

    try:
        from falkordb import FalkorDB
    except ImportError as exc:
        print(f"\n  FAIL - falkordb client not installed: {exc}")
        return 1

    print(f"\nEndpoint       {config.falkordb_host}:{config.falkordb_port}")
    print(f"Graph          {config.falkordb_graph_name}")

    try:
        client = FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        existing = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        print(f"\n  FAIL - cannot reach FalkorDB: {type(exc).__name__}: {exc}")
        return 1

    if config.falkordb_graph_name not in existing:
        print(f"\n  FAIL - graph {config.falkordb_graph_name!r} does not exist.")
        print(f"  Graphs present: {existing or '(none)'}")
        print("  Run: python scripts/ingest_smoke_document.py")
        return 1

    graph = client.select_graph(config.falkordb_graph_name)

    results: dict[str, list] = {}
    for title, cypher in QUERIES.items():
        print(f"\n--- {title} ---")
        print(f"  Cypher: {cypher}")
        try:
            rows = run_query(graph, cypher)
        except Exception as exc:  # noqa: BLE001
            print(f"  ERROR: {type(exc).__name__}: {exc}")
            results[title] = []
            continue
        results[title] = rows
        if not rows:
            print("  (no rows)")
        for row in rows:
            print(f"  {row}")

    # Acceptance: provenance, at least one entity, at least one relationship.
    print("\n" + "=" * 62)
    print("Acceptance")
    checks = [
        ("document provenance object", bool(results.get("documents (provenance)"))),
        ("at least one chunk", bool(results.get("chunks per document"))),
        ("at least one extracted entity", bool(results.get("extracted entities"))),
        (
            "at least one entity-to-entity relationship",
            bool(results.get("entity to entity relationships")),
        ),
        (
            "entity traceable back to its document",
            bool(results.get("entity provenance back to document")),
        ),
    ]
    failed = 0
    for label, ok in checks:
        print(f"  {'PASS' if ok else 'FAIL'}  {label}")
        if not ok:
            failed += 1

    print("\nResult")
    if failed:
        print(f"  FAIL - {failed} of {len(checks)} acceptance checks did not pass")
        return 1
    print("  PASS - the ingested graph is queryable and traceable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
