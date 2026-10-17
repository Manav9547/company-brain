"""Schema conventions, checked against the live graph.

Needs an ingested graph. Run with:

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import pytest

PHYSICAL_EDGE_TYPES = {"PART_OF", "MENTIONED_IN", "RELATES"}
ONTOLOGY_RELATIONS = ["DEPENDS_ON", "OWNS", "AFFECTS"]


def test_only_known_physical_edge_types_exist(live_graph):
    """Ontology relations are rel_type values, never physical edge types."""
    present = {
        row[0]
        for row in live_graph.query("MATCH ()-[r]->() RETURN DISTINCT type(r)").result_set
    }
    assert present <= PHYSICAL_EDGE_TYPES, (
        f"unexpected physical edge types: {sorted(present - PHYSICAL_EDGE_TYPES)}"
    )


@pytest.mark.parametrize("ontology_relation", ONTOLOGY_RELATIONS)
def test_ontology_relations_are_not_edge_types(live_graph, ontology_relation):
    """Guards against anyone writing MATCH ()-[:DEPENDS_ON]->()."""
    count = live_graph.query(
        f"MATCH ()-[r:{ontology_relation}]->() RETURN count(r)"
    ).result_set[0][0]
    assert count == 0, (
        f"{ontology_relation} exists as a physical edge type; the documented "
        "schema says it should only be a RELATES.rel_type value"
    )


def test_semantic_relations_live_in_rel_type(live_graph):
    """Every RELATES edge carries a non-empty rel_type."""
    total = live_graph.query(
        "MATCH ()-[r:RELATES]->() RETURN count(r)"
    ).result_set[0][0]
    if total == 0:
        pytest.skip("graph holds no RELATES edges")
    untyped = live_graph.query(
        "MATCH ()-[r:RELATES]->() WHERE r.rel_type IS NULL RETURN count(r)"
    ).result_set[0][0]
    assert untyped == 0, f"{untyped} RELATES edges have no rel_type"


def test_provenance_path_direction_holds(live_graph):
    """PART_OF runs Document->Chunk, not the direction the name suggests."""
    forward = live_graph.query(
        "MATCH (:Document)-[:PART_OF]->(:Chunk) RETURN count(*)"
    ).result_set[0][0]
    backward = live_graph.query(
        "MATCH (:Chunk)-[:PART_OF]->(:Document) RETURN count(*)"
    ).result_set[0][0]
    assert forward > 0, "no (Document)-[:PART_OF]->(Chunk) edges"
    assert backward == 0, "PART_OF direction changed; update the queries"


def test_live_entities_all_have_names(live_graph):
    """A NULL name means finalize() deletes the entity as a stub."""
    null_named = live_graph.query(
        "MATCH (e:__Entity__) WHERE e.name IS NULL RETURN count(e)"
    ).result_set[0][0]
    assert null_named == 0, (
        f"{null_named} entities have a NULL name; finalize() deletes these "
        "as stubs. Check for a reserved-name ontology collision."
    )
    total = live_graph.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0]
    assert total > 0, "graph has no entities at all"


def test_every_entity_carries_both_labels(live_graph):
    """Extracted entities get __Entity__ plus their ontology label."""
    bare = live_graph.query(
        "MATCH (e:__Entity__) WHERE size(labels(e)) < 2 RETURN e.name"
    ).result_set
    assert not bare, f"entities with no ontology label: {[r[0] for r in bare]}"


def test_every_entity_has_provenance(live_graph):
    """No entity exists without a chunk it was mentioned in."""
    orphans = live_graph.query(
        "MATCH (e:__Entity__) WHERE NOT (e)-[:MENTIONED_IN]->(:Chunk) "
        "RETURN e.name"
    ).result_set
    assert not orphans, f"entities with no provenance: {[r[0] for r in orphans]}"


def test_entity_traces_back_to_a_document(live_graph):
    """The full provenance path resolves for at least one entity."""
    rows = live_graph.query(
        "MATCH (d:Document)-[:PART_OF]->(c:Chunk)<-[:MENTIONED_IN]-(e:__Entity__) "
        "RETURN e.name, d.id LIMIT 5"
    ).result_set
    assert rows, "no entity traces back to a Document"
