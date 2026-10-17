"""Benchmark graph: provenance, idempotency and schema conventions.

Needs the benchmark graph ingested. Run with:

    python scripts/select_benchmark_subset.py --limit 8
    python scripts/ingest_benchmark.py
    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import load_config  # noqa: E402
from benchmark_adapter import MANIFEST_PATH, Manifest  # noqa: E402
from entity_resolution import load_entities_from_graph, propose_merges  # noqa: E402

PHYSICAL_EDGE_TYPES = {"PART_OF", "MENTIONED_IN", "RELATES", "NEXT_CHUNK"}


@pytest.fixture(scope="session")
def benchmark_graph(request):
    """The benchmark graph, separate from the Day 1 smoke graph."""
    falkordb = pytest.importorskip("falkordb")
    config = load_config(require=False)
    name = config.falkordb_benchmark_graph_name
    try:
        client = falkordb.FalkorDB(
            host=config.falkordb_host,
            port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password,
        )
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        reason = f"FalkorDB unreachable ({type(exc).__name__})"
        if request.config.getoption("--require-graph"):
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)
    if name not in graphs:
        reason = f"benchmark graph {name!r} not ingested"
        if request.config.getoption("--require-graph"):
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)
    return client.select_graph(name)


@pytest.fixture(scope="session")
def manifest():
    if not MANIFEST_PATH.exists():
        pytest.skip("no benchmark manifest")
    return Manifest.read(MANIFEST_PATH)


# -- The two graphs stay separate --------------------------------------


def test_benchmark_graph_is_not_the_smoke_graph():
    config = load_config(require=False)
    assert config.falkordb_benchmark_graph_name != config.falkordb_graph_name


def test_no_smoke_documents_leaked_into_the_benchmark_graph(benchmark_graph):
    """Synthetic smoke content must not contaminate benchmark results."""
    leaked = benchmark_graph.query(
        "MATCH (d:Document) WHERE d.id STARTS WITH 'smoke:' RETURN d.id"
    ).result_set
    assert not leaked, f"smoke documents in the benchmark graph: {leaked}"


def test_every_benchmark_document_is_namespaced(benchmark_graph):
    rows = benchmark_graph.query("MATCH (d:Document) RETURN d.id").result_set
    assert rows, "benchmark graph holds no documents"
    for (doc_id,) in rows:
        assert doc_id.startswith("erb:"), f"unexpected document id {doc_id!r}"


# -- Manifest agreement ------------------------------------------------


def test_graph_contains_exactly_the_manifest_documents(benchmark_graph, manifest):
    expected = {r["document_id"] for r in manifest.records}
    present = {
        row[0]
        for row in benchmark_graph.query("MATCH (d:Document) RETURN d.id").result_set
    }
    assert present == expected, (
        f"missing {sorted(expected - present)}, unexpected {sorted(present - expected)}"
    )


def test_manifest_records_no_invented_metadata(manifest):
    """Fields the dataset does not publish stay null in the manifest."""
    for record in manifest.records:
        for absent in ("timestamp", "url", "author", "permissions"):
            assert record[absent] is None, (
                f"{record['doc_id']} has a value for {absent}, which the "
                "dataset does not publish"
            )


# -- Provenance --------------------------------------------------------


def test_every_entity_traces_to_a_document(benchmark_graph):
    total = benchmark_graph.query(
        "MATCH (e:__Entity__) RETURN count(e)"
    ).result_set[0][0]
    traced = benchmark_graph.query(
        "MATCH (e:__Entity__) "
        "WHERE (e)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(:Document) "
        "RETURN count(DISTINCT e)"
    ).result_set[0][0]
    assert total > 0, "benchmark graph holds no entities"
    assert traced == total, f"{total - traced} of {total} entities have no document"


def test_every_chunk_belongs_to_a_document(benchmark_graph):
    orphans = benchmark_graph.query(
        "MATCH (c:Chunk) WHERE NOT (:Document)-[:PART_OF]->(c) RETURN count(c)"
    ).result_set[0][0]
    assert orphans == 0, f"{orphans} chunks have no document"


def test_relates_edges_carry_a_fact_string(benchmark_graph):
    """A relationship without its supporting sentence is unauditable."""
    total = benchmark_graph.query(
        "MATCH ()-[r:RELATES]->() RETURN count(r)"
    ).result_set[0][0]
    if total == 0:
        pytest.skip("no RELATES edges")
    factless = benchmark_graph.query(
        "MATCH ()-[r:RELATES]->() WHERE r.fact IS NULL RETURN count(r)"
    ).result_set[0][0]
    assert factless == 0, f"{factless} RELATES edges carry no fact text"


# -- Schema conventions hold here too ----------------------------------


def test_only_known_physical_edge_types(benchmark_graph):
    present = {
        row[0]
        for row in benchmark_graph.query(
            "MATCH ()-[r]->() RETURN DISTINCT type(r)"
        ).result_set
    }
    assert present <= PHYSICAL_EDGE_TYPES, (
        f"unexpected edge types: {sorted(present - PHYSICAL_EDGE_TYPES)}"
    )


@pytest.mark.parametrize(
    "ontology_relation",
    ["DEPENDS_ON", "OWNS", "AFFECTS", "PART_OF_SYSTEM", "MEMBER_OF", "INVOLVES"],
)
def test_ontology_relations_are_not_physical_edges(benchmark_graph, ontology_relation):
    count = benchmark_graph.query(
        f"MATCH ()-[r:{ontology_relation}]->() RETURN count(r)"
    ).result_set[0][0]
    assert count == 0, f"{ontology_relation} became a physical edge type"


def test_entities_have_names_and_ontology_labels(benchmark_graph):
    null_named = benchmark_graph.query(
        "MATCH (e:__Entity__) WHERE e.name IS NULL RETURN count(e)"
    ).result_set[0][0]
    assert null_named == 0, f"{null_named} entities with NULL name"
    bare = benchmark_graph.query(
        "MATCH (e:__Entity__) WHERE size(labels(e)) < 2 RETURN count(e)"
    ).result_set[0][0]
    assert bare == 0, f"{bare} entities carry no ontology label"


# -- Idempotency -------------------------------------------------------


def test_no_duplicate_documents(benchmark_graph):
    dups = benchmark_graph.query(
        "MATCH (d:Document) WITH d.id AS id, count(*) AS n WHERE n > 1 RETURN id, n"
    ).result_set
    assert not dups, f"duplicate documents: {dups}"


def test_no_duplicate_chunks_per_document(benchmark_graph):
    rows = benchmark_graph.query(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk) "
        "RETURN d.id AS id, count(c) AS n, count(DISTINCT c.index) AS distinct"
    ).result_set
    for doc_id, n, distinct in rows:
        assert n == distinct, (
            f"{doc_id}: {n} chunks but {distinct} distinct indexes"
        )


def test_no_duplicate_relationships(benchmark_graph):
    dups = benchmark_graph.query(
        "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__) "
        "WITH a.name AS s, r.rel_type AS t, b.name AS o, count(*) AS n "
        "WHERE n > 1 RETURN s, t, o, n"
    ).result_set
    assert not dups, f"duplicate RELATES edges: {dups}"


def test_no_duplicate_entity_ids(benchmark_graph):
    dups = benchmark_graph.query(
        "MATCH (e:__Entity__) WITH e.id AS id, count(*) AS n WHERE n > 1 "
        "RETURN id, n"
    ).result_set
    assert not dups, f"duplicate entity ids: {dups}"


# -- Resolution quality ------------------------------------------------


def test_no_unresolved_duplicate_entities(benchmark_graph):
    groups = propose_merges(load_entities_from_graph(benchmark_graph))
    assert not groups, (
        "entities that should be one: "
        + "; ".join(f"{[m.name for m in g.members]}" for g in groups)
    )
