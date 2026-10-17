"""Read-only schema dump for the live graph.

Answers "what is actually in there?" without running ingestion. Every
query is a read; nothing is created, modified, or deleted.

    python scripts/show_schema.py

The important fact this prints: the only physical relationship types the
SDK emits are PART_OF, MENTIONED_IN and RELATES. Ontology relations such
as DEPENDS_ON are values of the ``rel_type`` property on RELATES edges,
not edge types. ``MATCH ()-[:DEPENDS_ON]->()`` matches nothing.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402

# Physical relationship types graphrag_sdk 1.4.0 creates. Anything else
# showing up means the SDK changed and the queries need revisiting.
KNOWN_EDGE_TYPES = frozenset({"PART_OF", "MENTIONED_IN", "RELATES"})

STRUCTURAL_LABELS = frozenset({"Document", "Chunk", "__GraphRAGConfig__"})


def section(title: str) -> None:
    print(f"\n{title}")
    print("-" * len(title))


def main() -> int:
    try:
        config = load_config()
    except ConfigError as exc:
        print(f"FAIL - {exc}")
        return 1

    try:
        from falkordb import FalkorDB
    except ImportError as exc:
        print(f"FAIL - falkordb client not installed: {exc}")
        return 1

    try:
        client = FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL - cannot reach FalkorDB: {type(exc).__name__}: {exc}")
        return 1

    print("=" * 62)
    print("Company Brain - live graph schema (read-only)")
    print("=" * 62)
    print(f"\nEndpoint  {config.falkordb_host}:{config.falkordb_port}")
    print(f"Graph     {config.falkordb_graph_name}")
    print(f"On host   {graphs}")

    if config.falkordb_graph_name not in graphs:
        print(f"\nFAIL - graph {config.falkordb_graph_name!r} does not exist.")
        print("Run: python scripts/ingest_smoke_document.py")
        return 1

    graph = client.select_graph(config.falkordb_graph_name)

    def rows(cypher: str):
        return graph.query(cypher).result_set

    section("Node labels (count)")
    label_rows = rows(
        "MATCH (n) UNWIND labels(n) AS label "
        "RETURN label, count(*) AS n ORDER BY label"
    )
    for label, count in label_rows:
        kind = "structural" if label in STRUCTURAL_LABELS else "entity"
        print(f"  {label:<22} {count:>4}   {kind}")

    section("Node properties by label")
    for label, _ in label_rows:
        key_rows = rows(f"MATCH (n:`{label}`) RETURN keys(n) LIMIT 1")
        keys = sorted(key_rows[0][0]) if key_rows else []
        print(f"  {label}")
        print(f"    {', '.join(keys) or '(none)'}")

    section("Physical relationship types (count)")
    edge_rows = rows(
        "MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n ORDER BY t"
    )
    unexpected = []
    for edge_type, count in edge_rows:
        flag = "" if edge_type in KNOWN_EDGE_TYPES else "   <- UNEXPECTED"
        if flag:
            unexpected.append(edge_type)
        print(f"  {edge_type:<22} {count:>4}{flag}")

    section("Relationship properties by type")
    for edge_type, _ in edge_rows:
        key_rows = rows(f"MATCH ()-[r:`{edge_type}`]->() RETURN keys(r) LIMIT 1")
        keys = sorted(key_rows[0][0]) if key_rows else []
        print(f"  {edge_type}")
        print(f"    {', '.join(keys) or '(none)'}")

    section("Semantic relations (rel_type property on RELATES)")
    for rel_type, count in rows(
        "MATCH ()-[r:RELATES]->() RETURN r.rel_type AS t, count(*) AS n "
        "ORDER BY t"
    ):
        print(f"  {rel_type!s:<22} {count:>4}")
    print("\n  Query these with r.rel_type, NOT as edge types:")
    print("    MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__)")
    print("    WHERE r.rel_type = 'DEPENDS_ON' RETURN a.name, b.name")

    section("Provenance path")
    print("  (Document)-[:PART_OF]->(Chunk)<-[:MENTIONED_IN]-(:__Entity__)")
    for row in rows(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk)<-[:MENTIONED_IN]-(e:__Entity__) "
        "RETURN d.id AS doc, count(DISTINCT c) AS chunks, "
        "count(DISTINCT e) AS entities"
    ):
        print(f"  {row[0]}: {row[1]} chunk(s), {row[2]} entities")

    section("Integrity")
    null_named = rows(
        "MATCH (e:__Entity__) WHERE e.name IS NULL RETURN count(e)"
    )[0][0]
    orphans = rows(
        "MATCH (e:__Entity__) WHERE NOT (e)-[:MENTIONED_IN]->(:Chunk) "
        "RETURN count(e)"
    )[0][0]
    print(f"  entities with NULL name   {null_named}   "
          f"{'OK' if null_named == 0 else 'BAD - finalize() will delete these'}")
    print(f"  entities with no chunk    {orphans}   "
          f"{'OK' if orphans == 0 else 'WARNING - no provenance'}")

    if unexpected:
        print(f"\nFAIL - unknown relationship types: {unexpected}")
        return 1
    if null_named:
        print("\nFAIL - NULL-name entities present")
        return 1

    print("\nPASS - schema matches the documented shape")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
