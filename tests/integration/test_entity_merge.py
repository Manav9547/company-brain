"""The two source-verified merges, and the properties a merge must keep.

Needs the benchmark graph with merges applied:

    python scripts/merge_entities.py --apply
    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import load_config  # noqa: E402
from entity_resolution import load_entities_from_graph, propose_merges  # noqa: E402
from merge_entities import pick_survivor  # noqa: E402


@pytest.fixture(scope="session")
def bench(request):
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


def one(graph, cypher, params=None):
    rows = graph.query(cypher, params or {}).result_set
    return rows[0][0] if rows else None


# -- The duplicates are gone -------------------------------------------


@pytest.mark.parametrize("gone", ["hosted service", "Tomás Rivera"])
def test_duplicate_entity_no_longer_exists(bench, gone):
    count = one(
        bench, "MATCH (e:__Entity__) WHERE e.name = $n RETURN count(e)", {"n": gone}
    )
    assert count == 0, f"{gone!r} should have been merged away"


@pytest.mark.parametrize(
    "survivor_id,name,type_",
    [
        ("hosted__service", "Hosted", "Service"),
        ("tomas_rivera__person", "Tomas Rivera", "Person"),
    ],
)
def test_survivor_exists_with_canonical_name(bench, survivor_id, name, type_):
    row = bench.query(
        "MATCH (e:__Entity__ {id:$i}) RETURN e.name, e.type", {"i": survivor_id}
    ).result_set
    assert row, f"survivor {survivor_id!r} is missing"
    assert row[0][0] == name
    assert row[0][1] == type_


# -- Provenance was preserved, not lost --------------------------------


@pytest.mark.parametrize(
    "survivor_id,alias",
    [
        ("hosted__service", "hosted service"),
        ("tomas_rivera__person", "Tomás Rivera"),
    ],
)
def test_duplicate_name_is_kept_as_an_alias(bench, survivor_id, alias):
    """The old spelling must stay resolvable after the merge."""
    aliases = one(
        bench, "MATCH (e:__Entity__ {id:$i}) RETURN e.aliases", {"i": survivor_id}
    )
    assert aliases, f"{survivor_id!r} has no aliases recorded"
    assert alias in aliases


@pytest.mark.parametrize(
    "survivor_id,min_docs",
    [("hosted__service", 4), ("tomas_rivera__person", 2)],
)
def test_survivor_inherited_the_duplicate_documents(bench, survivor_id, min_docs):
    """A merge must widen provenance, never narrow it.

    'Hosted' reached 3 documents and 'hosted service' 1; the survivor
    must reach all 4. 'Tomas Rivera' reached 1 and the accented form 2
    (one shared), so the survivor must reach 2.
    """
    docs = one(
        bench,
        "MATCH (e:__Entity__ {id:$i})-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(d:Document) "
        "RETURN count(DISTINCT d)",
        {"i": survivor_id},
    )
    assert docs >= min_docs, f"{survivor_id} reaches {docs} documents, expected {min_docs}"


def test_hosted_kept_all_its_relationships(bench):
    """Re-pointing must not drop the survivor's own edges."""
    edges = one(
        bench,
        "MATCH (e:__Entity__ {id:'hosted__service'})-[r:RELATES]-() RETURN count(r)",
    )
    assert edges >= 8, f"Hosted has {edges} RELATES edges, expected at least 8"


def test_no_dangling_edges_left_by_the_merge(bench):
    """Every RELATES endpoint still resolves to a live entity."""
    dangling = one(
        bench,
        "MATCH (a)-[r:RELATES]->(b) "
        "WHERE a.name IS NULL OR b.name IS NULL RETURN count(r)",
    )
    assert dangling == 0, f"{dangling} RELATES edges point at a nameless node"


# -- R3 still holds ----------------------------------------------------


def test_hosted_component_was_not_merged_into_hosted_service(bench):
    """Different types never merge, however identical the name."""
    row = bench.query(
        "MATCH (e:__Entity__ {id:'hosted__component'}) RETURN e.name, e.type"
    ).result_set
    assert row, "the Component 'Hosted' was deleted; R3 was violated"
    assert row[0] == ["Hosted", "Component"]


def test_redwood_inference_ambiguity_is_left_alone(bench):
    """Recorded as an ambiguity, not silently resolved.

    'Redwood Inference' exists under several types at once. The Day 2
    report called it a Team/Service pair; it is in fact three-way --
    Service (3 documents), Team (3) and Customer (1). Nothing in the
    source says which is correct, so no rule may pick one, and R3
    forbids merging across types regardless.

    Asserted as a property rather than an exact list, because
    extraction is non-deterministic and a rebuild may find a different
    set of types. What must hold is that they all survive.
    """
    types = sorted(
        row[0]
        for row in bench.query(
            "MATCH (e:__Entity__) WHERE e.name = 'Redwood Inference' RETURN e.type"
        ).result_set
    )
    if len(types) < 2:
        pytest.skip("no cross-type ambiguity for this name in this build")
    assert len(types) == len(set(types)), (
        f"duplicate entities of the same type survived: {types}"
    )
    assert "Service" in types and "Team" in types, types


# -- Idempotency and cleanliness ---------------------------------------


def test_no_merge_groups_remain(bench):
    """The gate: R1-R5 find nothing left to merge."""
    groups = propose_merges(load_entities_from_graph(bench))
    assert not groups, (
        "unmerged groups remain: "
        + "; ".join(str([m.name for m in g.members]) for g in groups)
    )


def test_rerunning_the_merge_is_a_no_op(bench):
    """propose_merges is what drives the script; empty means no-op."""
    assert propose_merges(load_entities_from_graph(bench)) == []


def test_survivor_selection_is_deterministic():
    """Same members in any order pick the same survivor."""
    from entity_resolution import EntityRecord

    spans = '{"c": [{"start": 0, "end": 1}]}'
    a = EntityRecord(name="Tomas Rivera", type="Person", spans=spans)
    b = EntityRecord(name="Tomás Rivera", type="Person", spans=spans)
    assert pick_survivor([a, b])[0].name == "Tomas Rivera"
    assert pick_survivor([b, a])[0].name == "Tomas Rivera"


def test_survivor_is_the_shortest_name():
    from entity_resolution import EntityRecord

    spans = '{"c": [{"start": 0, "end": 1}]}'
    members = [
        EntityRecord(name="hosted service", type="Service", spans=spans),
        EntityRecord(name="Hosted", type="Service", spans=spans),
    ]
    assert pick_survivor(members)[0].name == "Hosted"
