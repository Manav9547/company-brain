"""Quality inspection of the benchmark graph. Read-only.

Reports what the graph actually contains, how much of it traces back to
a source document, and which entities appear in more than one document.
Every Cypher query is printed so it can be repeated in the FalkorDB UI.

    python scripts/inspect_benchmark_graph.py
    python scripts/inspect_benchmark_graph.py --paths   # multi-hop samples
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app_config import ConfigError, load_config  # noqa: E402
from benchmark_adapter import MANIFEST_PATH, Manifest  # noqa: E402
from entity_resolution import (  # noqa: E402
    find_ungrounded,
    load_entities_from_graph,
    propose_merges,
)

KNOWN_EDGE_TYPES = {"PART_OF", "MENTIONED_IN", "RELATES", "NEXT_CHUNK"}


def section(title: str) -> None:
    print(f"\n{title}")
    print("-" * 68)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paths", action="store_true", help="sample multi-hop paths")
    args = parser.parse_args()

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

    graph_name = config.falkordb_benchmark_graph_name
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

    if graph_name not in graphs:
        print(f"FAIL - graph {graph_name!r} does not exist.")
        print("Run: python scripts/ingest_benchmark.py")
        return 1

    graph = client.select_graph(graph_name)

    def q(cypher: str, params=None):
        return graph.query(cypher, params or {}).result_set

    print("=" * 68)
    print("Company Brain - benchmark graph inspection (read-only)")
    print("=" * 68)
    print(f"\nGraph  {graph_name}")

    problems: list[str] = []

    # -- Counts --------------------------------------------------------
    section("Node counts by label")
    print("  MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) ORDER BY l")
    for label, count in q(
        "MATCH (n) UNWIND labels(n) AS l RETURN l, count(*) AS n ORDER BY l"
    ):
        print(f"    {label:<22} {count:>5}")

    section("Physical relationship counts")
    print("  MATCH ()-[r]->() RETURN type(r), count(*) ORDER BY type(r)")
    for edge_type, count in q(
        "MATCH ()-[r]->() RETURN type(r) AS t, count(*) AS n ORDER BY t"
    ):
        flag = "" if edge_type in KNOWN_EDGE_TYPES else "   <- UNEXPECTED"
        if flag:
            problems.append(f"unexpected edge type {edge_type}")
        print(f"    {edge_type:<22} {count:>5}{flag}")

    section("Semantic relationship counts (r.rel_type on RELATES)")
    print("  MATCH ()-[r:RELATES]->() RETURN r.rel_type, count(*) ORDER BY count(*) DESC")
    rel_rows = q(
        "MATCH ()-[r:RELATES]->() RETURN r.rel_type AS t, count(*) AS n "
        "ORDER BY n DESC"
    )
    if not rel_rows:
        problems.append("no RELATES edges at all")
    for rel_type, count in rel_rows:
        print(f"    {str(rel_type):<22} {count:>5}")

    # -- Observed type pairs, to inform future ontology patterns -------
    section("Observed (source label, rel_type, target label) triples")
    print("  Use these to tighten ontology patterns later. Declaring a")
    print("  pattern whitelist before measuring deletes real edges.")
    triples = q(
        "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__) "
        "RETURN labels(a), r.rel_type, labels(b)"
    )
    shapes = Counter()
    for a_labels, rel_type, b_labels in triples:
        a = next((x for x in a_labels if x != "__Entity__"), "?")
        b = next((x for x in b_labels if x != "__Entity__"), "?")
        shapes[(a, str(rel_type), b)] += 1
    for (a, rel_type, b), count in shapes.most_common(25):
        print(f"    ({a}) -[{rel_type}]-> ({b})   x{count}")

    # -- Provenance ----------------------------------------------------
    section("Document provenance")
    print("  MATCH (d:Document) RETURN d.id, d.content_hash")
    docs = q("MATCH (d:Document) RETURN d.id AS id, d.content_hash AS h ORDER BY id")
    print(f"    {len(docs)} documents")
    for doc_id, _ in docs:
        print(f"      {doc_id}")

    manifest_ids = set()
    if MANIFEST_PATH.exists():
        manifest = Manifest.read(MANIFEST_PATH)
        manifest_ids = {r["document_id"] for r in manifest.records}
        graph_ids = {row[0] for row in docs}
        missing = manifest_ids - graph_ids
        extra = graph_ids - manifest_ids
        print(f"\n    manifest documents   {len(manifest_ids)}")
        print(f"    in graph             {len(graph_ids)}")
        if missing:
            problems.append(f"{len(missing)} manifest documents absent from the graph")
            print(f"    MISSING from graph   {sorted(missing)}")
        if extra:
            print(f"    extra in graph       {sorted(extra)}")

    section("Chunks per document")
    print("  MATCH (d:Document)-[:PART_OF]->(c:Chunk) RETURN d.id, count(c)")
    chunk_rows = q(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk) "
        "RETURN d.id AS id, count(c) AS n, count(DISTINCT c.index) AS distinct "
        "ORDER BY id"
    )
    for doc_id, n, distinct in chunk_rows:
        flag = "" if n == distinct else f"   <- {n} chunks, {distinct} indexes"
        if flag:
            problems.append(f"{doc_id} has duplicate chunks")
        print(f"    {doc_id[:46]:<48} {n:>3}{flag}")

    section("Entity traceability")
    total_entities = q("MATCH (e:__Entity__) RETURN count(e)")[0][0]
    traceable = q(
        "MATCH (e:__Entity__) WHERE (e)-[:MENTIONED_IN]->(:Chunk) RETURN count(e)"
    )[0][0]
    to_document = q(
        "MATCH (e:__Entity__) WHERE (e)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(:Document) "
        "RETURN count(DISTINCT e)"
    )[0][0]
    print(f"    entities                       {total_entities}")
    print(f"    with a MENTIONED_IN chunk      {traceable}")
    print(f"    reaching a Document            {to_document}")
    if total_entities and to_document < total_entities:
        orphan = total_entities - to_document
        problems.append(f"{orphan} entities cannot be traced to a document")
        print(f"    NOT traceable                  {orphan}")

    # -- Cross-document entities ---------------------------------------
    section("Entities appearing in more than one document")
    print(
        "  MATCH (d:Document)-[:PART_OF]->(:Chunk)<-[:MENTIONED_IN]-(e:__Entity__)\n"
        "  WITH e, count(DISTINCT d) AS docs WHERE docs > 1 RETURN e.name, docs"
    )
    cross = q(
        "MATCH (d:Document)-[:PART_OF]->(:Chunk)<-[:MENTIONED_IN]-(e:__Entity__) "
        "WITH e, count(DISTINCT d) AS docs WHERE docs > 1 "
        "RETURN e.name AS name, labels(e) AS labels, docs ORDER BY docs DESC, name"
    )
    if not cross:
        print("    none - no entity was recognised across two documents")
    for name, labels, docs in cross[:30]:
        label = next((x for x in labels if x != "__Entity__"), "?")
        print(f"    {str(name)[:40]:<42} {label:<12} {docs} documents")

    # -- Resolution quality --------------------------------------------
    section("Entity resolution")
    entities = load_entities_from_graph(graph)
    merges = propose_merges(entities)
    ungrounded = find_ungrounded(entities)
    print(f"    entities            {len(entities)}")
    print(f"    ungrounded (no span){len(ungrounded):>5}")
    print(f"    proposed merges     {len(merges):>5}")
    for group in merges[:15]:
        names = ", ".join(repr(m.name) for m in group.members)
        print(f"      {names} -> {group.canonical_name!r}")
    if ungrounded:
        print("    ungrounded entities (quarantine, not merged):")
        for entity in ungrounded[:15]:
            print(f"      {entity.name!r} ({entity.type})")

    # -- Integrity -----------------------------------------------------
    section("Integrity")
    null_named = q("MATCH (e:__Entity__) WHERE e.name IS NULL RETURN count(e)")[0][0]
    untyped = q(
        "MATCH ()-[r:RELATES]->() WHERE r.rel_type IS NULL RETURN count(r)"
    )[0][0]
    dup_ids = q(
        "MATCH (e:__Entity__) WITH e.id AS id, count(*) AS n WHERE n > 1 RETURN count(id)"
    )[0][0]
    dup_docs = q(
        "MATCH (d:Document) WITH d.id AS id, count(*) AS n WHERE n > 1 RETURN count(id)"
    )[0][0]
    # A self-loop is an entity related to itself. It carries no
    # information and is always an extraction artifact.
    self_loops = q(
        "MATCH (e:__Entity__)-[r:RELATES]->(e) RETURN count(r)"
    )[0][0]
    if self_loops:
        for name, rel_type in q(
            "MATCH (e:__Entity__)-[r:RELATES]->(e) "
            "RETURN e.name, r.rel_type LIMIT 10"
        ):
            print(f"    self-loop: ({name}) -[{rel_type}]-> itself")

    for label, value in [
        ("entities with NULL name", null_named),
        ("RELATES without rel_type", untyped),
        ("duplicate entity ids", dup_ids),
        ("duplicate document ids", dup_docs),
        ("self-loop RELATES edges", self_loops),
    ]:
        status = "OK" if value == 0 else "PROBLEM"
        if value:
            problems.append(f"{label}: {value}")
        print(f"    {label:<30} {value:>5}   {status}")

    # -- Multi-hop paths -----------------------------------------------
    if args.paths:
        section("Sample multi-hop paths (verify against the source text)")
        print(
            "  MATCH p=(a:__Entity__)-[r1:RELATES]->(b:__Entity__)-[r2:RELATES]->(c:__Entity__)\n"
            "  WHERE a <> c RETURN a.name, r1.rel_type, b.name, r2.rel_type, c.name"
        )
        hops = q(
            "MATCH (a:__Entity__)-[r1:RELATES]->(b:__Entity__)-[r2:RELATES]->(c:__Entity__) "
            "WHERE a <> c "
            "RETURN a.name, r1.rel_type, b.name, r2.rel_type, c.name LIMIT 15"
        )
        if not hops:
            print("    none - the graph has no two-hop entity chains")
        for a, r1, b, r2, c in hops:
            print(f"    ({a}) -[{r1}]-> ({b}) -[{r2}]-> ({c})")

        section("Facts with their source document (traceability)")
        print(
            "  MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__),\n"
            "        (d:Document)-[:PART_OF]->(c:Chunk)<-[:MENTIONED_IN]-(a)\n"
            "  RETURN a.name, r.rel_type, b.name, r.fact, d.id"
        )
        facts = q(
            "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__), "
            "(d:Document)-[:PART_OF]->(c:Chunk)<-[:MENTIONED_IN]-(a) "
            "RETURN a.name, r.rel_type, b.name, r.fact, d.id LIMIT 10"
        )
        for a, rel, b, fact, doc in facts:
            print(f"\n    ({a}) -[{rel}]-> ({b})")
            print(f"      fact  : {str(fact)[:100]}")
            print(f"      source: {doc}")

    # -- Verdict -------------------------------------------------------
    print("\n" + "=" * 68)
    if problems:
        print(f"ISSUES ({len(problems)}):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("PASS - no structural problems found")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
