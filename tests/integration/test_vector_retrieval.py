"""Vector and hybrid retrieval against the live graph.

    python -m pytest tests/integration --require-graph

These make real embedding calls, so they are few and targeted.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from content_retrieval import ContentError, RetrievalMode  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

QUESTION = (
    "What are the three runtime precision settings introduced for "
    "controlling fp32 vs lower precision execution?"
)
EXPECTED_DOC = "erb:github:dsid_426ca69578a84dd4af512e5a2782086e"
GENERIC_ONLY = "the service system runtime project team"


@pytest.fixture(scope="session")
def api(request):
    retriever = GraphRetriever()
    try:
        retriever.connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    return retriever


@pytest.fixture(scope="session")
def modes(api):
    """One search per mode, reused across tests to limit API calls."""
    return {
        mode: api.search_content(QUESTION, limit=5, mode=mode)
        for mode in ("lexical", "vector", "hybrid")
    }


# -- Case 1: dimension compatibility -----------------------------------


def test_query_embedding_matches_the_stored_dimension(api):
    vector = api.embed_query("dimension probe")
    assert len(vector) == api.config.embedding_dimension


def test_stored_config_matches_the_configured_embedder(api):
    """A model or dimension drift would silently poison neighbours."""
    rows = api.connect().query(
        "MATCH (c:__GraphRAGConfig__) "
        "RETURN c.embedding_model, c.embedding_dimension"
    ).result_set
    if not rows:
        pytest.skip("no __GraphRAGConfig__ node in this graph")
    model, dimension = rows[0]
    assert model == api.config.embedding_model
    assert dimension == api.config.embedding_dimension


def test_every_chunk_has_an_embedding(api):
    graph = api.connect()
    total = graph.query("MATCH (c:Chunk) RETURN count(c)").result_set[0][0]
    embedded = graph.query(
        "MATCH (c:Chunk) WHERE c.embedding IS NOT NULL RETURN count(c)"
    ).result_set[0][0]
    assert embedded == total > 0


# -- Cases 5, 6: provenance and exact quotes ---------------------------


@pytest.mark.parametrize("mode", ["lexical", "vector", "hybrid"])
def test_every_result_carries_full_provenance(modes, mode):
    result = modes[mode]
    assert not result.abstained, result.abstain_reason
    for item in result.evidence:
        assert item.evidence_id.startswith("ev_")
        assert item.document_id
        assert item.chunk_id
        assert item.match_method == mode
        assert item.rank >= 1


@pytest.mark.parametrize("mode", ["lexical", "vector", "hybrid"])
def test_every_passage_is_an_exact_substring_of_its_chunk(api, modes, mode):
    graph = api.connect()
    for item in modes[mode].evidence:
        if item.status.value == "incomplete":
            assert item.passage == ""
            continue
        rows = graph.query(
            "MATCH (c:Chunk {id: $id}) RETURN c.text", {"id": item.chunk_id}
        ).result_set
        assert rows, f"chunk {item.chunk_id} missing"
        assert item.passage in rows[0][0]


# -- Case 7: fusion deduplicates ---------------------------------------


def test_hybrid_returns_each_chunk_once(modes):
    ids = [e.chunk_id for e in modes["hybrid"].evidence]
    assert len(ids) == len(set(ids))


def test_hybrid_records_both_retriever_ranks_where_they_agree(modes):
    overlapping = [
        e for e in modes["hybrid"].evidence if len(e.retriever_ranks) > 1
    ]
    if not overlapping:
        pytest.skip("no chunk appeared in both candidate lists")
    for item in overlapping:
        assert set(item.retriever_ranks) == {"lexical", "vector"}


def test_hybrid_diagnostics_report_the_fusion(modes):
    fusion = modes["hybrid"].diagnostics.get("fusion")
    assert fusion
    assert fusion["method"] == "reciprocal_rank_fusion"
    assert fusion["fused_candidates"] >= 1


# -- Case 8: determinism ------------------------------------------------


@pytest.mark.parametrize("mode", ["lexical", "hybrid"])
def test_ordering_is_deterministic(api, mode):
    """Vector is excluded: it would cost two more embedding calls, and
    its ordering is covered by the pure fusion tests."""
    first = api.search_content(QUESTION, limit=5, mode=mode)
    second = api.search_content(QUESTION, limit=5, mode=mode)
    assert [e.chunk_id for e in first.evidence] == [
        e.chunk_id for e in second.evidence
    ]


# -- Case 9: the lexical baseline is unchanged -------------------------


def test_lexical_remains_the_default(api):
    assert api.search_content(QUESTION, limit=3).method == "lexical"


def test_lexical_mode_matches_the_default(api, modes):
    explicit = modes["lexical"]
    default = api.search_content(QUESTION, limit=5)
    assert [e.chunk_id for e in explicit.evidence] == [
        e.chunk_id for e in default.evidence
    ]


# -- Case 10: failure is surfaced, never silently swapped --------------


def test_vector_failure_is_surfaced_and_not_replaced_by_lexical(api, monkeypatch):
    """A caller asking for vector must not receive lexical results."""

    def boom(self, text):
        raise RuntimeError("embedding service unavailable")

    monkeypatch.setattr(GraphRetriever, "embed_query", boom)
    result = api.search_content(QUESTION, limit=5, mode="vector")
    assert result.abstained
    assert "vector retrieval unavailable" in result.abstain_reason
    assert result.evidence == []
    assert result.method == "vector"
    assert any("No fallback" in limit for limit in result.limitations)


def test_hybrid_still_works_when_vector_fails(api, monkeypatch):
    """Hybrid degrades to the lexical half, and says so in diagnostics."""

    def boom(self, text):
        raise RuntimeError("embedding service unavailable")

    monkeypatch.setattr(GraphRetriever, "embed_query", boom)
    result = api.search_content(QUESTION, limit=5, mode="hybrid")
    assert not result.abstained
    assert result.evidence
    assert result.diagnostics["vector"]["error"]


# -- Case 11: generic queries stay unanswerable in every mode ----------


@pytest.mark.parametrize("mode", ["lexical", "vector", "hybrid"])
def test_generic_only_query_abstains_in_every_mode(api, mode):
    """Vector neighbours of a generic query are not answer-bearing."""
    result = api.search_content(GENERIC_ONLY, limit=5, mode=mode)
    assert result.abstained
    assert "generic" in result.abstain_reason
    assert result.evidence == []


def test_invalid_mode_is_rejected_at_the_service_boundary(api):
    with pytest.raises(ContentError):
        api.search_content(QUESTION, mode="semantic")


# -- Score semantics ---------------------------------------------------


@pytest.mark.parametrize("mode", ["lexical", "vector", "hybrid"])
def test_scores_are_never_described_as_probabilities(modes, mode):
    rendered = " ".join(modes[mode].limitations).lower()
    assert "not a probability" in rendered or "ranking signal" in rendered
    for item in modes[mode].evidence:
        semantics = item.to_dict()["score_semantics"].lower()
        assert "probability" in semantics  # as a denial
        assert "not a probability" in semantics


def test_mode_is_reported_on_every_item(modes):
    for mode, result in modes.items():
        assert result.method == mode
        assert result.diagnostics["mode"] == mode
        for item in result.evidence:
            assert item.match_method == mode
            assert RetrievalMode(item.match_method)
