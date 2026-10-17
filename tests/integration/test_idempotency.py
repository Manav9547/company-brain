"""Duplicate detection against the live graph.

Needs an ingested graph. Run with:

    python -m pytest tests/integration --require-graph

These check graph *state*, not exit codes: additive ingestion exits zero
while quietly doubling chunks and edges.
"""

from __future__ import annotations


def test_no_duplicate_documents(live_graph):
    """Exactly one node per logical document id."""
    rows = live_graph.query(
        "MATCH (d:Document) RETURN d.id AS id, count(*) AS n"
    ).result_set
    assert rows, "graph holds no Document node"
    for doc_id, count in rows:
        assert count == 1, f"document {doc_id!r} appears {count} times"


def test_no_duplicate_chunks_for_a_document(live_graph):
    """A rerun must re-use a document's chunks, not append a new set.

    This is the first thing additive ingestion breaks, and it happens
    before any duplicate entity is visible.
    """
    rows = live_graph.query(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk) "
        "RETURN d.id AS id, count(c) AS chunks, "
        "count(DISTINCT c.index) AS distinct_indexes"
    ).result_set
    assert rows, "no (Document)-[:PART_OF]->(Chunk) edges"
    for doc_id, chunks, distinct_indexes in rows:
        assert chunks == distinct_indexes, (
            f"document {doc_id!r} has {chunks} chunks but only "
            f"{distinct_indexes} distinct chunk indexes - reruns appended "
            "a duplicate chunk set"
        )


def test_no_duplicate_relationships(live_graph):
    """No two RELATES edges carry the same (source, rel_type, target)."""
    duplicates = live_graph.query(
        "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__) "
        "WITH a.name AS s, r.rel_type AS t, b.name AS o, count(*) AS n "
        "WHERE n > 1 RETURN s, t, o, n"
    ).result_set
    assert not duplicates, f"duplicate RELATES edges: {duplicates}"


def test_no_duplicate_mention_edges(live_graph):
    """One MENTIONED_IN edge per (entity, chunk) pair."""
    duplicates = live_graph.query(
        "MATCH (e:__Entity__)-[m:MENTIONED_IN]->(c:Chunk) "
        "WITH e.name AS entity, c.id AS chunk, count(m) AS n "
        "WHERE n > 1 RETURN entity, chunk, n"
    ).result_set
    assert not duplicates, f"duplicate MENTIONED_IN edges: {duplicates}"


def test_no_duplicate_entity_ids(live_graph):
    """Entity id is the dedup key; two nodes sharing one is a bug."""
    duplicates = live_graph.query(
        "MATCH (e:__Entity__) WITH e.id AS id, count(*) AS n "
        "WHERE n > 1 RETURN id, n"
    ).result_set
    assert not duplicates, f"duplicate entity ids: {duplicates}"
