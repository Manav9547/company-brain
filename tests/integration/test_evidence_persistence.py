"""Evidence survives the write, the reload, and repeated ingestion.

Writes only to CompanyBrainPhaseG2. The protected graphs are checked
before and after to prove isolation.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from relationship_evidence import (  # noqa: E402
    EvidenceStatus,
    build_evidence,
)
from relationship_evidence_store import (  # noqa: E402
    G2_GRAPH,
    PROTECTED_GRAPHS,
    EvidenceStore,
    ProtectedGraphError,
)
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

DOC_ID = "g2_doc_1"
CHUNK_ID = "g2_chunk_1"
CHUNK_TEXT = (
    "Release notes for the indexer rollout. "
    "The Indexer calls Origin Mapper during release. "
    "The Indexer depends on Origin Mapper for origin persistence. "
    "Checkout Service does not depend on Payments API."
)
CHUNK2_ID = "g2_chunk_2"
CHUNK2_TEXT = (
    "Architecture overview. The Indexer depends on Origin Mapper "
    "to resolve artifact origins."
)

INDEXER = "g2_indexer__service"
ORIGIN = "g2_origin_mapper__service"


def seed_graph(store: EvidenceStore) -> None:
    """Create the minimal document/chunk/entity scaffold the evidence
    links to. Uses the real schema: Document-[:PART_OF]->Chunk."""
    g = store.connect()
    g.query(
        "MERGE (d:Document {id: $doc}) "
        "MERGE (c1:Chunk {id: $c1}) SET c1.text = $t1, c1.index = 0 "
        "MERGE (c2:Chunk {id: $c2}) SET c2.text = $t2, c2.index = 1 "
        "MERGE (d)-[:PART_OF]->(c1) MERGE (d)-[:PART_OF]->(c2)",
        {"doc": DOC_ID, "c1": CHUNK_ID, "t1": CHUNK_TEXT,
         "c2": CHUNK2_ID, "t2": CHUNK2_TEXT},
    )
    g.query(
        "MERGE (s:__Entity__ {id: $sid}) SET s.name = 'Indexer', s.type = 'Service' "
        "MERGE (o:__Entity__ {id: $oid}) SET o.name = 'Origin Mapper', o.type = 'Service'",
        {"sid": INDEXER, "oid": ORIGIN},
    )


def make(quote, chunk_id=CHUNK_ID, chunk_text=CHUNK_TEXT,
         predicate="DEPENDS_ON"):
    return build_evidence(
        chunk_id=chunk_id, chunk_text=chunk_text, document_id=DOC_ID,
        quote=quote, subject_id=INDEXER, subject_name="Indexer",
        object_id=ORIGIN, object_name="Origin Mapper",
        subject_type="Service", object_type="Service",
        predicate=predicate, extraction_model="fixture")


@pytest.fixture(scope="module")
def store(request):
    try:
        GraphRetriever().connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    s = EvidenceStore(G2_GRAPH)
    s.reset()
    seed_graph(s)
    return s


def protected_counts():
    out = {}
    for name in ("CompanyBrainSmokeTest", "CompanyBrainBenchmark"):
        g = GraphRetriever(graph_name=name).connect()
        out[name] = (
            g.query("MATCH (n) RETURN count(n)").result_set[0][0],
            g.query("MATCH ()-[r]->() RETURN count(r)").result_set[0][0],
        )
    return out


# -- Isolation ---------------------------------------------------------


def test_the_store_refuses_to_target_a_protected_graph():
    for name in sorted(PROTECTED_GRAPHS):
        with pytest.raises(ProtectedGraphError):
            EvidenceStore(name)


def test_protected_graphs_are_untouched_by_the_experiment(store):
    before = protected_counts()
    store.write(make("The Indexer depends on Origin Mapper for origin "
                     "persistence."))
    assert protected_counts() == before


def test_evidence_nodes_are_not_labelled_entity(store):
    """The SDK writer would add __Entity__ to any non-structural label,
    which would corrupt every entity count in the retrieval layer."""
    store.write(make("The Indexer depends on Origin Mapper for origin "
                     "persistence."))
    rows = store.connect().query(
        "MATCH (e:RelationshipEvidence) RETURN labels(e)").result_set
    assert rows
    for (labels,) in rows:
        assert "__Entity__" not in labels


# -- Quote exactness survives the round trip ---------------------------


def test_an_exact_quote_round_trips(store):
    quote = "The Indexer depends on Origin Mapper for origin persistence."
    record = make(quote)
    store.write(record)
    stored = store.read(record.evidence_id)
    assert stored is not None
    assert stored["source_quote"] == quote


def test_the_stored_quote_still_matches_the_stored_chunk(store):
    """The strongest check: re-derive the quote from the chunk text as
    persisted, not from the fixture in memory."""
    quote = "The Indexer depends on Origin Mapper for origin persistence."
    record = make(quote)
    store.write(record)
    for row in store.complete_provenance():
        if row["evidence_id"] != record.evidence_id:
            continue
        assert row["source_quote"] in row["chunk_text"]
        start = int(store.read(record.evidence_id)["quote_start"])
        end = int(store.read(record.evidence_id)["quote_end"])
        assert row["chunk_text"][start:end] == row["source_quote"]
        return
    pytest.fail("evidence did not resolve to complete provenance")


# -- Provenance completeness -------------------------------------------


def test_every_record_resolves_to_its_chunk_and_document(store):
    store.write(make("The Indexer depends on Origin Mapper for origin "
                     "persistence."))
    rows = store.complete_provenance()
    assert rows
    for row in rows:
        assert row["document_id"] == DOC_ID
        assert row["chunk_id"] in (CHUNK_ID, CHUNK2_ID)


def test_writing_reports_whether_links_were_made(store):
    result = store.write(make("The Indexer depends on Origin Mapper for "
                              "origin persistence."))
    assert result["fully_linked"] is True


def test_an_unknown_endpoint_leaves_provenance_incomplete(store):
    """A missing entity must surface, not silently look successful."""
    record = build_evidence(
        chunk_id=CHUNK_ID, chunk_text=CHUNK_TEXT, document_id=DOC_ID,
        quote="The Indexer calls Origin Mapper during release.",
        subject_id=INDEXER, subject_name="Indexer",
        object_id="g2_does_not_exist", object_name="Origin Mapper",
        predicate="CALLS")
    result = store.write(record)
    assert result["fully_linked"] is False
    assert result["links"]["link_object"] is False


# -- Multiple occurrences remain distinct ------------------------------


def test_two_occurrences_of_one_relationship_stay_separate(store):
    """The defect that forced a custom writer: the SDK's MERGE plus
    SET r += properties keeps one edge and the last quote only."""
    a = make("The Indexer depends on Origin Mapper for origin persistence.")
    b = make("The Indexer depends on Origin Mapper to resolve artifact "
             "origins.", chunk_id=CHUNK2_ID, chunk_text=CHUNK2_TEXT)
    store.write(a)
    store.write(b)

    assert a.evidence_id != b.evidence_id
    found = store.evidence_for_pair(INDEXER, ORIGIN)
    quotes = {row["source_quote"] for row in found}
    assert a.source_quote in quotes
    assert b.source_quote in quotes


def test_occurrences_keep_their_own_chunk(store):
    a = make("The Indexer depends on Origin Mapper for origin persistence.")
    b = make("The Indexer depends on Origin Mapper to resolve artifact "
             "origins.", chunk_id=CHUNK2_ID, chunk_text=CHUNK2_TEXT)
    store.write(a)
    store.write(b)
    by_id = {r["evidence_id"]: r for r in store.evidence_for_pair(INDEXER, ORIGIN)}
    assert by_id[a.evidence_id]["chunk_id"] == CHUNK_ID
    assert by_id[b.evidence_id]["chunk_id"] == CHUNK2_ID


# -- Contradictory evidence is preserved, not reconciled ---------------


def test_contradictory_evidence_is_kept_alongside(store):
    supporting = make("The Indexer depends on Origin Mapper for origin "
                      "persistence.")
    denying = build_evidence(
        chunk_id=CHUNK_ID, chunk_text=CHUNK_TEXT, document_id=DOC_ID,
        quote="Checkout Service does not depend on Payments API.",
        subject_id=INDEXER, subject_name="Checkout Service",
        object_id=ORIGIN, object_name="Payments API",
        predicate="DEPENDS_ON")
    store.write(supporting)
    store.write(denying)

    statuses = {r["evidence_id"]: r["verification_status"]
                for r in store.evidence_for_pair(INDEXER, ORIGIN)}
    assert statuses[supporting.evidence_id] == EvidenceStatus.SOURCE_BACKED.value
    assert statuses[denying.evidence_id] == EvidenceStatus.CONTRADICTED.value


# -- Idempotency -------------------------------------------------------


def test_repeating_an_identical_write_creates_nothing_new(store):
    record = make("The Indexer depends on Origin Mapper for origin "
                  "persistence.")
    store.write(record)
    before = store.count()
    for _ in range(3):
        store.write(record)
    assert store.count() == before


def test_a_rebuilt_identical_record_has_the_same_id(store):
    quote = "The Indexer depends on Origin Mapper for origin persistence."
    assert make(quote).evidence_id == make(quote).evidence_id


# -- Reload ------------------------------------------------------------


def test_evidence_survives_a_reconnect(store, tmp_path):
    """Reopen the graph through a fresh client and compare snapshots.

    A successful write call is not proof of persistence.
    """
    store.write(make("The Indexer depends on Origin Mapper for origin "
                     "persistence."))
    before = store.snapshot(tmp_path / "before.json").read_text(
        encoding="utf-8")

    reopened = EvidenceStore(G2_GRAPH)
    after = reopened.snapshot(tmp_path / "after.json").read_text(
        encoding="utf-8")
    assert before == after
    assert reopened.count() > 0


# -- Eligibility uses real stored records ------------------------------


def test_stored_eligibility_matches_the_record(store):
    supported = make("The Indexer depends on Origin Mapper for origin "
                     "persistence.")
    store.write(supported)
    stored = store.read(supported.evidence_id)
    assert str(stored["strong_impact_eligible"]).lower() == "true"


def test_a_negated_occurrence_is_never_eligible_once_stored(store):
    denying = build_evidence(
        chunk_id=CHUNK_ID, chunk_text=CHUNK_TEXT, document_id=DOC_ID,
        quote="Checkout Service does not depend on Payments API.",
        subject_id=INDEXER, subject_name="Checkout Service",
        object_id=ORIGIN, object_name="Payments API",
        predicate="DEPENDS_ON")
    store.write(denying)
    stored = store.read(denying.evidence_id)
    assert str(stored["strong_impact_eligible"]).lower() == "false"


def test_nothing_stored_is_human_reviewed(store):
    store.write(make("The Indexer depends on Origin Mapper for origin "
                     "persistence."))
    for row in store.all_evidence():
        assert row["verification_status"] != EvidenceStatus.HUMAN_REVIEWED.value
        assert row.get("review_status") == "none"
