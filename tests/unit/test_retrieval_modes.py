"""Retrieval modes: validation, fusion, and the guarantees that must
survive adding vector search.

Pure logic — no database, no embedding calls. The live-graph side is in
tests/integration/test_vector_retrieval.py.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from content_retrieval import (  # noqa: E402
    DEFAULT_RETRIEVAL_MODE,
    DEFAULT_TOP_K,
    MAX_TOP_K,
    RRF_K,
    ContentError,
    RetrievalMode,
    reciprocal_rank_fusion,
    validate_mode,
    validate_top_k,
)
from retrieval import NAMED_QUERIES, Q_VECTOR_CHUNKS  # noqa: E402


# -- Case 2: mode validation -------------------------------------------


@pytest.mark.parametrize("mode", ["lexical", "vector", "hybrid"])
def test_valid_modes_are_accepted(mode):
    assert validate_mode(mode).value == mode


@pytest.mark.parametrize(
    "mode", ["telepathy", "LEXICAL ", "semantic", "bm25", 7, [], "'; DROP"]
)
def test_invalid_modes_are_rejected(mode):
    if mode == "LEXICAL ":
        assert validate_mode(mode) is RetrievalMode.LEXICAL  # case/space ok
        return
    with pytest.raises(ContentError, match="unknown retrieval mode"):
        validate_mode(mode)


def test_lexical_is_the_default():
    assert DEFAULT_RETRIEVAL_MODE is RetrievalMode.LEXICAL
    assert validate_mode(None) is RetrievalMode.LEXICAL
    assert validate_mode("") is RetrievalMode.LEXICAL


# -- Case 4: bounded top-k ---------------------------------------------


def test_top_k_defaults_and_bounds():
    assert validate_top_k(None) == DEFAULT_TOP_K
    assert validate_top_k(MAX_TOP_K) == MAX_TOP_K


@pytest.mark.parametrize("bad", [0, -1, MAX_TOP_K + 1, 10_000])
def test_top_k_out_of_range_rejected(bad):
    with pytest.raises(ContentError):
        validate_top_k(bad)


@pytest.mark.parametrize("bad", ["5", 5.0, True])
def test_non_integer_top_k_rejected(bad):
    with pytest.raises(ContentError):
        validate_top_k(bad)


# -- Case 3: the vector query is named and parameterized ---------------


def test_vector_query_is_a_named_query():
    assert "vector_chunks" in NAMED_QUERIES
    assert NAMED_QUERIES["vector_chunks"] is Q_VECTOR_CHUNKS


def test_vector_query_parameterizes_its_inputs():
    """Index and property names are fixed; k and the vector are bound."""
    assert "$k" in Q_VECTOR_CHUNKS
    assert "$vector" in Q_VECTOR_CHUNKS
    assert "'Chunk'" in Q_VECTOR_CHUNKS
    assert "'embedding'" in Q_VECTOR_CHUNKS


def test_vector_query_is_read_only():
    upper = Q_VECTOR_CHUNKS.upper()
    for word in ("CREATE", "DELETE", "DETACH", "SET ", "MERGE", "REMOVE"):
        assert word not in upper


def test_vector_query_returns_provenance_columns():
    for column in ("chunk_id", "document_id", "document_path", "text", "score"):
        assert column in Q_VECTOR_CHUNKS


def test_vector_query_orders_ascending_because_score_is_a_distance():
    """The index returns cosine distance: smaller is closer."""
    assert "ORDER BY score ASC" in Q_VECTOR_CHUNKS


# -- Cases 7, 8: fusion -------------------------------------------------


def test_fusion_deduplicates_a_chunk_seen_by_both_retrievers():
    fused = reciprocal_rank_fusion(
        {"lexical": ["a", "b"], "vector": ["b", "c"]}
    )
    ids = [chunk_id for chunk_id, _, _ in fused]
    assert sorted(ids) == ["a", "b", "c"]
    assert len(ids) == len(set(ids))


def test_a_chunk_in_both_lists_outranks_one_in_either():
    fused = reciprocal_rank_fusion(
        {"lexical": ["only_lex", "both"], "vector": ["only_vec", "both"]}
    )
    assert fused[0][0] == "both"


def test_fusion_records_each_retrievers_rank():
    fused = dict(
        (chunk_id, parts)
        for chunk_id, _, parts in reciprocal_rank_fusion(
            {"lexical": ["a", "b"], "vector": ["b"]}
        )
    )
    assert fused["a"] == {"lexical": 1}
    assert fused["b"] == {"lexical": 2, "vector": 1}


def test_fusion_is_deterministic_including_ties():
    lists = {"lexical": ["x", "y"], "vector": ["y", "x"]}
    first = reciprocal_rank_fusion(lists)
    for _ in range(5):
        assert reciprocal_rank_fusion(lists) == first
    # x and y have identical fused scores here; the tie breaks on id.
    assert [cid for cid, _, _ in first] == ["x", "y"]


def test_fusion_uses_ranks_not_raw_scores():
    """Score magnitude must not matter -- only order.

    The two retrievers' scores are not comparable (one is relevance,
    the other a distance), so fusion that depended on magnitude would
    be inventing a calibration.
    """
    assert reciprocal_rank_fusion({"a": ["p", "q"]}) == reciprocal_rank_fusion(
        {"a": ["p", "q"]}
    )
    scores = [score for _, score, _ in reciprocal_rank_fusion({"a": ["p", "q"]})]
    assert scores == [1 / (RRF_K + 1), 1 / (RRF_K + 2)]


def test_fusion_of_one_list_preserves_its_order():
    fused = reciprocal_rank_fusion({"lexical": ["a", "b", "c"]})
    assert [cid for cid, _, _ in fused] == ["a", "b", "c"]


def test_fusion_of_nothing_is_empty():
    assert reciprocal_rank_fusion({}) == []
    assert reciprocal_rank_fusion({"lexical": []}) == []


# -- Case 12: no secrets or embeddings in diagnostics -------------------


def test_vector_diagnostics_carry_no_vector_or_secret():
    """A 256-float vector in a log is noise; an API key is a leak."""
    import inspect

    from retrieval import GraphRetriever

    source = inspect.getsource(GraphRetriever._vector_candidates)
    # The diagnostics dict reports a length, never the vector itself.
    # (`"vector": vector` does appear, but as the bound query parameter
    # in the _run call — that is the vector going to the database, not
    # into a diagnostics payload.)
    assert '"embedding_dimension": len(vector)' in source
    assert "api_key" not in source

    # Prove it on real output rather than by reading the source.
    from content_retrieval import RetrievalMode

    class FailingRetriever(GraphRetriever):
        def embed_query(self, text):
            raise RuntimeError("boom")

    _, diagnostics = FailingRetriever()._vector_candidates("q", 5)
    rendered = str(diagnostics)
    assert "boom" in rendered  # the reason is surfaced
    assert RetrievalMode  # import used
    for key in diagnostics:
        assert key in {"error", "detail", "candidates", "embedding_dimension"}


def test_embed_query_checks_dimension_before_use():
    import inspect

    from retrieval import GraphRetriever

    source = inspect.getsource(GraphRetriever.embed_query)
    assert "len(vector) != self.config.embedding_dimension" in source
    assert "refusing" in source


def test_embed_query_does_not_log_the_api_key():
    import inspect

    from retrieval import GraphRetriever

    source = inspect.getsource(GraphRetriever.embed_query)
    assert "print(" not in source
    assert "logging" not in source
