"""End-to-end: content retrieval, the unified endpoint, abstention.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from evidence import DEPENDENCY_PREDICATES  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

# A question whose answer is a passage, not an entity. Day 3 could not
# answer this: the graph holds no entity for "precision settings".
CONTENT_QUESTION = (
    "What are the three runtime precision settings introduced for "
    "controlling fp32 vs lower precision execution?"
)
CONTENT_EXPECTED_DOC = "erb:github:dsid_426ca69578a84dd4af512e5a2782086e"

IMPACT_QUESTION = "What depends on Redwood API?"
UNANSWERABLE = "What is the airspeed velocity of an unladen swallow?"
AMBIGUOUS = "Redwood Inference"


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
def http(api):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    return TestClient(app)


# -- Content retrieval -------------------------------------------------


def test_a_technical_content_question_returns_a_source_backed_passage(api):
    """The Day 4 goal: answer a question the graph alone cannot."""
    result = api.search_content(CONTENT_QUESTION, limit=5)
    assert not result.abstained, result.abstain_reason
    assert result.evidence
    docs = [e.document_id for e in result.evidence]
    assert CONTENT_EXPECTED_DOC in docs, (
        f"expected document not retrieved; got {docs}"
    )


def test_every_content_result_carries_exact_provenance(api):
    result = api.search_content(CONTENT_QUESTION, limit=5)
    for item in result.evidence:
        assert item.evidence_id.startswith("ev_")
        assert item.document_id
        assert item.chunk_id
        # The method string is now the retrieval mode. Lexical is the
        # default and remains the baseline retriever.
        assert item.match_method == "lexical"
        assert item.rank >= 1


def test_every_quoted_passage_is_verbatim_from_its_chunk(api):
    """A quote is never invented."""
    graph = api.connect()
    result = api.search_content(CONTENT_QUESTION, limit=5)
    for item in result.evidence:
        if item.status.value == "incomplete":
            assert item.passage == ""
            continue
        rows = graph.query(
            "MATCH (c:Chunk {id: $id}) RETURN c.text", {"id": item.chunk_id}
        ).result_set
        assert rows, f"chunk {item.chunk_id} not found"
        assert item.passage in rows[0][0], (
            "returned passage is not a literal substring of the chunk"
        )


def test_generic_only_query_abstains(api):
    """'the service system runtime' must not match everything."""
    result = api.search_content("the service system runtime", limit=5)
    assert result.abstained
    assert "generic" in (result.abstain_reason or "")
    assert result.evidence == []


def test_generic_terms_do_not_dominate_a_specific_query(api):
    """A specific term must outweigh generic ones in ranking."""
    result = api.search_content(CONTENT_QUESTION, limit=5)
    top = result.evidence[0]
    assert top.specific_terms_matched or top.generic_terms_matched
    assert top.document_id == CONTENT_EXPECTED_DOC


def test_no_result_query_abstains(api):
    result = api.search_content(UNANSWERABLE, limit=5)
    assert result.abstained
    assert result.evidence == []


def test_content_result_caps_are_enforced(api):
    for limit in (1, 3):
        result = api.search_content("escalation threshold latency", limit=limit)
        assert len(result.evidence) <= limit


def test_content_search_is_deterministic(api):
    first = [e.chunk_id for e in api.search_content(CONTENT_QUESTION, limit=5).evidence]
    second = [e.chunk_id for e in api.search_content(CONTENT_QUESTION, limit=5).evidence]
    assert first == second


def test_qualifiers_are_reported_when_present(api):
    """Negation must reach the caller, not be silently dropped."""
    result = api.search_content(
        "cross-region failover enabled by default hosted regional endpoint",
        limit=10,
    )
    if result.abstained:
        pytest.skip("no passage retrieved for this phrasing")
    flagged = [e for e in result.evidence if e.qualifiers_present]
    assert flagged, "no passage reported a qualifier; check the detector"
    for item in flagged:
        assert any("qualifying" in limit for limit in item.limitations)


# -- Unified endpoint --------------------------------------------------


def test_existing_endpoints_are_unchanged(http):
    assert http.get("/health").status_code == 200
    assert http.get("/ambiguities").status_code == 200
    assert http.get("/entities/search", params={"q": "Redwood API"}).status_code == 200
    assert http.post(
        "/investigations/impact", json={"question": "Redwood API"}
    ).status_code == 200


def test_content_question_through_the_unified_endpoint(http):
    body = http.post(
        "/investigations", json={"question": CONTENT_QUESTION, "mode": "content"}
    ).json()
    assert body["answer_status"] in ("answered", "partial")
    assert body["content_evidence"]
    assert body["mode_used"] == "content"
    assert body["routing_reason"]
    docs = [e["document_id"] for e in body["content_evidence"]]
    assert CONTENT_EXPECTED_DOC in docs


def test_impact_question_returns_a_chain_with_evidence_for_every_edge(http):
    body = http.post(
        "/investigations", json={"question": IMPACT_QUESTION, "hops": 2}
    ).json()
    assert body["mode_used"] == "impact"
    supported = [p for p in body["impact_paths"] if p["supports_impact_claim"]]
    assert supported, "no impact path was returned"
    multi = [p for p in supported if p["hops"] >= 2]
    assert multi, "no multi-hop chain was returned"
    for path in supported:
        assert path["path_shape"] == "chain"
        for rel in path["relationships"]:
            assert rel["rel_type"] in DEPENDENCY_PREDICATES
            assert rel["fact"]
            assert rel["provenance"]["document_ids"]


def test_every_impact_edge_has_a_verbatim_source_passage(http):
    body = http.post(
        "/investigations", json={"question": IMPACT_QUESTION, "hops": 2}
    ).json()
    assert body["edge_evidence"], "no edge evidence was attached"
    for item in body["edge_evidence"]:
        assert item["evidence_id"].startswith("ev_")
        assert item["passage"]
        assert item["chunk_id"]
        assert item["caveat"]


def test_every_claim_cites_evidence_or_is_labelled_a_hypothesis(http):
    for payload in [
        {"question": CONTENT_QUESTION, "mode": "content"},
        {"question": IMPACT_QUESTION, "hops": 2},
    ]:
        body = http.post("/investigations", json=payload).json()
        for claim in body["claims"]:
            if claim["evidence_ids"]:
                continue
            assert claim["status"] in ("inferred_hypothesis", "abstained"), (
                f"uncited claim not labelled a hypothesis: {claim}"
            )


def test_claim_evidence_ids_resolve_to_returned_evidence(http):
    body = http.post(
        "/investigations", json={"question": CONTENT_QUESTION, "mode": "content"}
    ).json()
    known = {e["evidence_id"] for e in body["content_evidence"]}
    known |= {e["evidence_id"] for e in body["edge_evidence"]}
    for claim in body["claims"]:
        for evidence in claim["evidence_ids"]:
            assert evidence in known, f"claim cites unknown evidence {evidence}"


def test_unanswerable_question_abstains(http):
    body = http.post("/investigations", json={"question": UNANSWERABLE}).json()
    assert body["answer_status"] == "abstained"
    assert body["impact_paths"] == []
    assert body["content_evidence"] == []
    assert body["limitations"]


def test_ambiguous_entity_is_not_silently_resolved(http):
    body = http.post(
        "/investigations", json={"question": AMBIGUOUS, "mode": "impact"}
    ).json()
    assert body["resolved_entity"] is None
    assert len(body["ambiguities"]) >= 2
    assert not [p for p in body["impact_paths"] if p["supports_impact_claim"]]
    assert len({a["type"] for a in body["ambiguities"]}) > 1


def test_related_to_never_reaches_an_impact_path(http):
    for question in [IMPACT_QUESTION, "What depends on Hosted?"]:
        body = http.post("/investigations", json={"question": question, "hops": 3}).json()
        for path in body["impact_paths"]:
            if not path["supports_impact_claim"]:
                continue
            for rel in path["relationships"]:
                assert rel["rel_type"] != "RELATED_TO"


def test_response_never_asserts_that_something_will_break(http):
    for question in [IMPACT_QUESTION, CONTENT_QUESTION, "What depends on Hosted?"]:
        text = http.post("/investigations", json={"question": question}).text.lower()
        for phrase in ("will break", "will fail", "guaranteed", "proves that"):
            assert phrase not in text


def test_input_validation_on_the_unified_endpoint(http):
    assert http.post("/investigations", json={}).status_code == 422
    assert http.post("/investigations", json={"question": ""}).status_code == 422
    assert http.post(
        "/investigations", json={"question": "x", "hops": 9}
    ).status_code == 422
    assert http.post(
        "/investigations", json={"question": "x", "max_results": 10_000}
    ).status_code == 422
    assert http.post(
        "/investigations", json={"question": "x", "mode": "telepathy"}
    ).status_code == 422


def test_content_search_endpoint(http):
    response = http.get("/content/search", params={"q": CONTENT_QUESTION, "limit": 3})
    assert response.status_code == 200
    body = response.json()
    assert body["method"] == "lexical"
    assert len(body["evidence"]) <= 3
    for item in body["evidence"]:
        assert "score_semantics" in item
        assert "probabil" not in item["score_semantics"].lower().replace(
            "not a probability", ""
        )


def test_retrieval_metadata_is_reported(http):
    body = http.post(
        "/investigations", json={"question": CONTENT_QUESTION, "mode": "content"}
    ).json()
    meta = body["retrieval_metadata"]
    assert meta["content_method"] == "lexical"
    assert meta["graph_hops"] <= 3
    assert set(meta["traversable_predicates"]) == DEPENDENCY_PREDICATES
