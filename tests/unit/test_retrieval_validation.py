"""Input validation, caps, and the allowlist. No database needed."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from retrieval import (  # noqa: E402
    ALL_REL_TYPES,
    DEFAULT_HOPS,
    DEFAULT_RESULTS,
    MAX_HOPS,
    MAX_QUERY_LENGTH,
    MAX_RESULTS,
    NAMED_QUERIES,
    TRAVERSABLE_REL_TYPES,
    GraphRetriever,
    RetrievalError,
    _path_shape,
    validate_entity_type,
    validate_hops,
    validate_limit,
    validate_query_text,
    validate_rel_types,
)


# -- Query text --------------------------------------------------------


@pytest.mark.parametrize("bad", ["", "   ", None, 123, []])
def test_empty_or_non_string_query_rejected(bad):
    with pytest.raises(RetrievalError):
        validate_query_text(bad)


def test_overlong_query_rejected():
    with pytest.raises(RetrievalError, match="exceeds"):
        validate_query_text("x" * (MAX_QUERY_LENGTH + 1))


def test_query_at_the_limit_is_accepted():
    assert validate_query_text("x" * MAX_QUERY_LENGTH)


def test_query_is_stripped():
    assert validate_query_text("  Redwood API  ") == "Redwood API"


# -- Hops --------------------------------------------------------------


def test_default_hops():
    assert validate_hops(None) == DEFAULT_HOPS
    assert DEFAULT_HOPS <= MAX_HOPS


@pytest.mark.parametrize("bad", [0, -1, MAX_HOPS + 1, 99])
def test_hops_out_of_range_rejected(bad):
    with pytest.raises(RetrievalError):
        validate_hops(bad)


@pytest.mark.parametrize("bad", ["2", 2.0, True, None.__class__])
def test_non_integer_hops_rejected(bad):
    if bad is None:
        return
    with pytest.raises(RetrievalError):
        validate_hops(bad)


def test_hard_cap_is_three():
    assert MAX_HOPS == 3
    assert validate_hops(MAX_HOPS) == 3


# -- Limits ------------------------------------------------------------


def test_default_limit():
    assert validate_limit(None) == DEFAULT_RESULTS


@pytest.mark.parametrize("bad", [0, -5, MAX_RESULTS + 1])
def test_limit_out_of_range_rejected(bad):
    with pytest.raises(RetrievalError):
        validate_limit(bad)


# -- Entity types ------------------------------------------------------


def test_unknown_entity_type_rejected():
    with pytest.raises(RetrievalError, match="unknown entity type"):
        validate_entity_type("Wombat")


@pytest.mark.parametrize("ok", ["Service", "Person", "Team", None, ""])
def test_known_entity_types_accepted(ok):
    validate_entity_type(ok)


# -- Relationship allowlist -------------------------------------------


def test_unknown_relationship_type_rejected():
    with pytest.raises(RetrievalError, match="unknown relationship type"):
        validate_rel_types(["NOT_A_REAL_TYPE"])


def test_injection_attempt_in_rel_type_rejected():
    """Rel types reach Cypher only through a parameter, but the
    allowlist refuses anything unrecognised regardless."""
    with pytest.raises(RetrievalError):
        validate_rel_types(["RELATES]->() DETACH DELETE n //"])


def test_default_traversal_excludes_related_to():
    """A weak link must never extend an impact path."""
    assert "RELATED_TO" not in TRAVERSABLE_REL_TYPES
    assert "RELATED_TO" in ALL_REL_TYPES
    assert set(validate_rel_types(None)) == set(TRAVERSABLE_REL_TYPES)


def test_traversable_types_are_exactly_the_dependency_predicates():
    from evidence import DEPENDENCY_PREDICATES

    assert set(TRAVERSABLE_REL_TYPES) == DEPENDENCY_PREDICATES


# -- No arbitrary Cypher ----------------------------------------------


def test_only_named_queries_can_run():
    retriever = GraphRetriever()
    with pytest.raises(RetrievalError, match="no such query"):
        retriever._run("MATCH (n) DETACH DELETE n", {})


def test_named_queries_are_a_closed_set():
    """Adding a query must be a deliberate edit, not a silent one."""
    assert set(NAMED_QUERIES) == {
        "search_entities",
        "entity_by_id",
        "one_hop",
        "impact_paths",
        "evidence_for_entity",
        "documents_for_entity",
        "all_entity_names",
        "all_relationships",
        "chunk_texts_for_entity",
        "cross_type_ambiguities",
        "fulltext_chunks",
        "term_document_frequency",
        "count_chunks",
        "vector_chunks",
    }


def test_no_named_query_mutates_the_graph():
    """Retrieval is read-only. No write clause may appear."""
    forbidden = (
        "CREATE", "DELETE", "DETACH", "SET ", "MERGE", "REMOVE", "DROP",
    )
    for name, cypher in NAMED_QUERIES.items():
        upper = cypher.upper()
        for word in forbidden:
            assert word not in upper, f"{name} contains {word.strip()!r}"


def test_only_depth_is_interpolated_and_it_is_validated():
    """The single formatted query takes a validated integer only."""
    interpolated = [n for n, q in NAMED_QUERIES.items() if "{depth}" in q]
    assert interpolated == ["impact_paths"]
    retriever = GraphRetriever()
    with pytest.raises(RetrievalError):
        retriever._run("impact_paths", {}, depth=99)


# -- Path shape --------------------------------------------------------


def _nodes(*ids):
    return [[i, i, "Service"] for i in ids]


def test_single_hop_is_always_a_chain():
    assert _path_shape(_nodes("a", "b"), [["DEPENDS_ON", "f", "a", "b"]]) == "chain"


def test_consistent_direction_is_a_chain():
    shape = _path_shape(
        _nodes("a", "b", "c"),
        [["DEPENDS_ON", "f", "a", "b"], ["DEPENDS_ON", "f", "b", "c"]],
    )
    assert shape == "chain"


def test_two_edges_into_a_shared_node_are_converging():
    """The real case: A and C are both PART_OF_SYSTEM B, so they are
    siblings under B, not a dependency chain."""
    shape = _path_shape(
        _nodes("a", "b", "c"),
        [["PART_OF_SYSTEM", "f", "a", "b"], ["PART_OF_SYSTEM", "f", "c", "b"]],
    )
    assert shape == "converging"


def test_two_edges_out_of_a_shared_node_are_diverging():
    shape = _path_shape(
        _nodes("a", "b", "c"),
        [["DEPENDS_ON", "f", "b", "a"], ["DEPENDS_ON", "f", "b", "c"]],
    )
    assert shape == "diverging"


def test_backward_chain_is_still_a_chain():
    shape = _path_shape(
        _nodes("a", "b", "c"),
        [["DEPENDS_ON", "f", "b", "a"], ["DEPENDS_ON", "f", "c", "b"]],
    )
    assert shape == "chain"
