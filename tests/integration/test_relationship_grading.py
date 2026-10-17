"""The relationship validator against the real benchmark graph.

Phase G. These tests assert the grading that protects impact claims,
and that running the evaluation never touches the graph.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from evaluate_relationships import evaluate  # noqa: E402
from relationship_validator import ValidationStatus  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

REDWOOD_EDGE = "redwood_api__service|PART_OF_SYSTEM|redwood_inference__team"


@pytest.fixture(scope="module")
def graded(request):
    try:
        return evaluate()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))


@pytest.fixture(scope="module")
def by_edge(graded):
    return {r["edge_id"]: r for r in graded["records"]}


def test_every_edge_is_graded(graded):
    assert graded["summary"]["total_relationships"] == len(graded["records"])
    assert graded["summary"]["total_relationships"] > 0


def test_no_edge_is_marked_human_reviewed(graded):
    for record in graded["records"]:
        assert record["verification_status"] != (
            ValidationStatus.HUMAN_REVIEWED.value)


def counts(graph_name=None):
    g = GraphRetriever(graph_name=graph_name).connect()
    return (
        g.query("MATCH (n) RETURN count(n)").result_set[0][0],
        g.query("MATCH ()-[r:RELATES]->() RETURN count(r)").result_set[0][0],
        g.query("MATCH (e:__Entity__) RETURN count(e)").result_set[0][0],
    )


def test_grading_does_not_mutate_the_graph():
    """Counts are compared before and after rather than pinned, since
    extraction counts vary between rebuilds."""
    before = counts()
    evaluate()
    assert counts() == before


def test_the_smoke_fixture_is_untouched():
    before = counts("CompanyBrainSmokeTest")
    evaluate()
    assert counts("CompanyBrainSmokeTest") == before


def test_no_record_claims_a_mutation(graded):
    assert all(r["graph_mutated"] is False for r in graded["records"])


# -- Step 7: the flagged Redwood edge ----------------------------------


def test_the_flagged_redwood_edge_is_not_a_trusted_hop(by_edge):
    """pf-ebr-003. A whole-document search found no sentence asserting
    this relationship; the validator must reach the same conclusion on
    its own, and must not treat the edge as impact-eligible."""
    record = by_edge.get(REDWOOD_EDGE)
    assert record is not None, "the flagged edge is missing from the graph"
    assert record["eligible_for_strong_impact"] is False
    assert record["verification_status"] != (
        ValidationStatus.SUPPORTED_BY_EVIDENCE.value)


def test_the_flagged_redwood_edge_is_not_declared_false(by_edge):
    """Absence of evidence is not evidence of absence. The record may
    say the relationship is unestablished, never that it is false."""
    record = by_edge[REDWOOD_EDGE]
    assert "false" not in record["review_reason"].lower()
    assert record["graph_mutated"] is False


def test_the_ambiguous_endpoint_is_recorded(by_edge):
    assert by_edge[REDWOOD_EDGE]["entity_identity_status"] == "ambiguous_type"


# -- Dependency claims -------------------------------------------------


def test_no_generic_predicate_is_ever_impact_eligible(graded):
    for record in graded["records"]:
        if record["predicate"] in {"RELATED_TO", "INVOLVES"}:
            assert record["eligible_for_strong_impact"] is False


def test_extracted_facts_are_not_treated_as_quotations(graded):
    """The root cause, asserted as a standing fact about this graph:
    no edge fact is a verbatim span of its source."""
    assert graded["summary"]["facts_that_are_verbatim_spans"] == 0


def test_every_graded_edge_explains_itself(graded):
    for record in graded["records"]:
        assert record["review_reason"]
        assert record["evaluator"].startswith("relationship_validator")
