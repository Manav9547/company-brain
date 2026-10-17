"""The API against the live benchmark graph.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from evidence import DEPENDENCY_PREDICATES  # noqa: E402


@pytest.fixture(scope="session")
def client(request):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app
    from retrieval import GraphRetriever, GraphUnavailable

    try:
        GraphRetriever().connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    return TestClient(app)


# -- Health ------------------------------------------------------------


def test_health_reports_graph_state(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["graph_reachable"] is True
    assert body["entities"] > 0
    assert body["documents"] > 0


def test_health_never_leaks_credentials(client):
    body = client.get("/health").text.lower()
    for leak in ("password", "api_key", "gemini", "secret", "token"):
        assert leak not in body


def test_health_reports_the_benchmark_graph_not_the_smoke_graph(client):
    from app_config import load_config

    config = load_config(require=False)
    assert client.get("/health").json()["graph"] == (
        config.falkordb_benchmark_graph_name
    )


# -- Entity search -----------------------------------------------------


def test_search_finds_a_known_entity(client):
    body = client.get("/entities/search", params={"q": "Redwood API"}).json()
    assert body["count"] >= 1
    assert any(e["name"] == "Redwood API" for e in body["entities"])


def test_search_finds_a_merged_entity_by_its_alias(client):
    """'hosted service' was merged into 'Hosted' and must still resolve."""
    body = client.get("/entities/search", params={"q": "hosted service"}).json()
    names = [e["name"] for e in body["entities"]]
    assert "Hosted" in names, names
    hosted = next(e for e in body["entities"] if e["name"] == "Hosted")
    assert "hosted service" in hosted["aliases"]


def test_search_with_no_match_returns_empty_and_says_so(client):
    body = client.get(
        "/entities/search", params={"q": "zzz-no-such-entity-zzz"}
    ).json()
    assert body["count"] == 0
    assert body["entities"] == []
    assert body["limitations"], "an empty result must explain itself"


def test_search_rejects_an_unknown_type(client):
    response = client.get(
        "/entities/search", params={"q": "Redwood", "type": "Wombat"}
    )
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "invalid_request"


def test_search_rejects_an_overlong_query(client):
    response = client.get("/entities/search", params={"q": "x" * 5000})
    assert response.status_code == 422


def test_search_respects_the_limit(client):
    body = client.get("/entities/search", params={"q": "e", "limit": 3}).json()
    assert len(body["entities"]) <= 3


# -- Impact: input handling --------------------------------------------


def test_impact_requires_an_input(client):
    response = client.post("/investigations/impact", json={})
    assert response.status_code == 400
    assert response.json()["detail"]["error"] == "invalid_request"


def test_impact_rejects_an_unknown_entity_id(client):
    response = client.post(
        "/investigations/impact", json={"entity_id": "no_such__service"}
    )
    assert response.status_code == 404
    assert response.json()["detail"]["error"] == "entity_not_found"


@pytest.mark.parametrize("hops", [0, 4, 99])
def test_impact_enforces_the_hop_cap(client, hops):
    response = client.post(
        "/investigations/impact", json={"question": "Redwood API", "hops": hops}
    )
    assert response.status_code == 422


def test_impact_on_a_missing_entity_abstains(client):
    body = client.post(
        "/investigations/impact", json={"question": "zzz-no-such-entity-zzz"}
    ).json()
    assert body["impact_candidates"] == []
    assert "No entity" in body["summary"]
    assert body["limitations"]


# -- Impact: ambiguity --------------------------------------------------


def test_ambiguous_name_returns_candidates_without_choosing(client):
    """'Redwood Inference' is a Team, a Service and a Customer."""
    body = client.post(
        "/investigations/impact", json={"question": "Redwood Inference"}
    ).json()
    assert body["resolved_entity"] is None
    assert len(body["ambiguities"]) >= 2
    assert body["impact_candidates"] == []
    assert "matches" in body["summary"]
    types = {a["type"] for a in body["ambiguities"]}
    assert len(types) >= 2, "ambiguity should span entity types"


def test_an_ambiguous_name_can_be_disambiguated_by_id(client):
    body = client.post(
        "/investigations/impact", json={"question": "Redwood Inference"}
    ).json()
    chosen = body["ambiguities"][0]["id"]
    second = client.post(
        "/investigations/impact", json={"entity_id": chosen}
    ).json()
    assert second["resolved_entity"]["id"] == chosen
    assert second["ambiguities"] == []


# -- Impact: evidence --------------------------------------------------


def test_impact_paths_carry_fact_and_provenance(client):
    body = client.post(
        "/investigations/impact", json={"question": "Redwood API", "hops": 2}
    ).json()
    assert body["impact_candidates"], "expected at least one impact path"
    for path in body["impact_candidates"]:
        for rel in path["relationships"]:
            assert rel["fact"], "an impact claim must carry its fact"
            assert rel["provenance"]["document_ids"], (
                "an impact claim must cite a document"
            )
            assert rel["evidence_level"] in (
                "extracted_not_verified",
                "source_supported",
            )


def test_every_impact_edge_is_a_dependency_predicate(client):
    body = client.post(
        "/investigations/impact", json={"question": "Redwood API", "hops": 2}
    ).json()
    for path in body["impact_candidates"]:
        for rel in path["relationships"]:
            assert rel["rel_type"] in DEPENDENCY_PREDICATES, (
                f"{rel['rel_type']} must not appear in an impact path"
            )


def test_related_to_never_appears_in_impact_candidates(client):
    """The central guarantee of the evidence policy."""
    for question in ["Redwood API", "Hosted", "Support", "Redwood"]:
        body = client.post(
            "/investigations/impact", json={"question": question, "hops": 3}
        ).json()
        for path in body.get("impact_candidates", []):
            for rel in path["relationships"]:
                assert rel["rel_type"] != "RELATED_TO", (
                    f"RELATED_TO leaked into impact for {question!r}"
                )


def test_weak_relationships_are_returned_as_context_not_impact(client):
    body = client.post(
        "/investigations/impact", json={"question": "Hosted", "hops": 2}
    ).json()
    for rel in body["context_relationships"]:
        assert rel["supports_impact_claim"] is False
        assert rel["evidence_reasons"], "a downgrade must explain itself"


def test_converging_paths_are_excluded_from_impact(client):
    """Siblings under a shared parent are not a dependency chain."""
    body = client.post(
        "/investigations/impact", json={"question": "Redwood API", "hops": 2, "limit": 50}
    ).json()
    for path in body["impact_candidates"]:
        assert path["path_shape"] == "chain", (
            f"{path['path_shape']} path was reported as impact"
        )


def test_response_never_claims_something_will_break(client):
    """Language check across several investigations."""
    banned = ("will break", "will fail", "guaranteed", "certainly", "proves")
    for question in ["Redwood API", "Hosted", "Support"]:
        text = client.post(
            "/investigations/impact", json={"question": question}
        ).text.lower()
        for phrase in banned:
            assert phrase not in text, f"{phrase!r} appeared for {question!r}"


def test_response_always_carries_limitations(client):
    for payload in [
        {"question": "Redwood API"},
        {"question": "Redwood Inference"},
        {"question": "zzz-nothing"},
    ]:
        body = client.post("/investigations/impact", json=payload).json()
        assert body["limitations"], f"no limitations for {payload}"


def test_supporting_documents_are_returned_for_a_resolved_entity(client):
    body = client.post(
        "/investigations/impact", json={"question": "Redwood API"}
    ).json()
    assert body["supporting_documents"]
    for doc in body["supporting_documents"]:
        assert doc["document_id"].startswith("erb:")
        assert doc["snippet"]


def test_no_fabricated_metadata_in_responses(client):
    """The dataset publishes no timestamps, URLs, authors or permissions."""
    text = client.post(
        "/investigations/impact", json={"question": "Redwood API"}
    ).text.lower()
    for invented in ('"url"', '"timestamp"', '"author"', '"permissions"'):
        assert invented not in text


# -- Database unavailable ----------------------------------------------


def test_health_reports_degraded_when_the_graph_is_missing(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import api
    from retrieval import GraphRetriever

    broken = GraphRetriever(graph_name="NoSuchGraph__apitest")
    monkeypatch.setattr(api, "_retriever", broken)
    body = TestClient(api.app).get("/health").json()
    assert body["status"] == "degraded"
    assert body["graph_reachable"] is False
    assert "does not exist" in body["detail"]


def test_search_returns_503_when_the_graph_is_missing(monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    import api
    from retrieval import GraphRetriever

    monkeypatch.setattr(
        api, "_retriever", GraphRetriever(graph_name="NoSuchGraph__apitest")
    )
    response = TestClient(api.app).get("/entities/search", params={"q": "x"})
    assert response.status_code == 503
    assert response.json()["detail"]["error"] == "graph_unavailable"
