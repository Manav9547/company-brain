"""The impact-response trust contract.

Endpoint binding and semantic verification are different things, and
the response must never let one stand in for the other.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from investigation import (  # noqa: E402
    ENDPOINT_BINDING_CAVEAT,
    InvestigationService,
    PathEvidenceStatus,
    VerificationStatus,
)
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

IMPACT_QUESTION = "What depends on Redwood API?"
AMBIGUOUS = "Redwood Inference"
NO_PATHS = "What depends on zzz-no-such-entity-zzz?"


@pytest.fixture(scope="session")
def service(request):
    api = GraphRetriever()
    try:
        api.connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    return InvestigationService(api)


@pytest.fixture(scope="session")
def impact(service):
    return service.investigate(IMPACT_QUESTION, hops=2, max_results=25)


def supported(body):
    return [p for p in body["impact_paths"] if p["supports_impact_claim"]]


# -- The contract is several fields, not one boolean -------------------


def test_every_path_carries_the_full_contract(impact):
    for path in supported(impact):
        assert path["path_evidence_status"] in {
            s.value for s in PathEvidenceStatus
        }
        assert path["claim_status"] in {
            "source_backed", "inferred_hypothesis", "insufficient_evidence"
        }
        assert isinstance(path["contains_unverified_edges"], bool)
        assert path["caveat"] == ENDPOINT_BINDING_CAVEAT


def test_every_edge_carries_its_own_verification_state(impact):
    for path in supported(impact):
        for rel in path["relationships"]:
            assert isinstance(rel["relationship_evidence"], bool)
            assert rel["verification_status"] in {
                s.value for s in VerificationStatus
            }


def test_endpoint_binding_does_not_imply_human_verification(impact):
    """The central guarantee. A path can be endpoint-bound and still
    carry no human review."""
    bound = [
        p for p in supported(impact)
        if p["path_evidence_status"]
        == PathEvidenceStatus.ALL_HOPS_ENDPOINT_BOUND.value
    ]
    if not bound:
        pytest.skip("no fully endpoint-bound path in this build")
    for path in bound:
        assert path["contains_unverified_edges"] is True
        for rel in path["relationships"]:
            assert rel["verification_status"] == (
                VerificationStatus.EXTRACTED_NOT_VERIFIED.value
            )


def test_nothing_is_marked_human_reviewed(service, impact):
    """No edge has a recorded review, so none may claim one."""
    for path in impact["impact_paths"]:
        for rel in path["relationships"]:
            assert rel["verification_status"] != (
                VerificationStatus.HUMAN_REVIEWED.value
            )


def test_the_caveat_says_binding_is_not_verification(impact):
    caveat = ENDPOINT_BINDING_CAVEAT.lower()
    assert "not semantic verification" in caveat
    assert "predicate" in caveat
    assert "direction" in caveat
    assert "same-named" in caveat


# -- One-hop supported, multi-hop partially supported ------------------


def test_source_backed_requires_binding_AND_verified_predicates(impact):
    """Endpoint binding alone is no longer enough to claim source_backed.

    It used to be: a path could read source_backed while an edge inside
    it read predicate_verified false. Both were accurate under their own
    definitions and badly misleading together, so source_backed now also
    requires every hop's predicate to be verified against its own
    sentence. A path that only clears the binding bar is an
    inferred_hypothesis, which is a weaker claim, not a denial.
    """
    for path in supported(impact):
        bound = path["path_evidence_status"] == (
            PathEvidenceStatus.ALL_HOPS_ENDPOINT_BOUND.value)
        verified = all(r.get("predicate_verified")
                       for r in path["relationships"])
        if bound and verified:
            assert path["claim_status"] == "source_backed"
        elif bound:
            assert path["claim_status"] == "inferred_hypothesis"


def test_no_source_backed_path_contains_an_unverified_edge(impact):
    """The guarantee the previous contract could not make."""
    for path in impact["impact_paths"]:
        if path.get("claim_status") != "source_backed":
            continue
        for rel in path["relationships"]:
            assert rel["predicate_verified"] is True, (
                f"source_backed path contains an unverified edge: "
                f"{rel['source']['name']} -> {rel['target']['name']}")


def test_a_path_with_one_unbound_hop_is_a_hypothesis(impact):
    """The flagship two-hop case: one hop bound, one not."""
    partial = [
        p for p in supported(impact)
        if p["path_evidence_status"]
        == PathEvidenceStatus.PARTIAL_ENDPOINT_BINDING.value
    ]
    if not partial:
        pytest.skip("no partially bound path in this build")
    for path in partial:
        assert path["claim_status"] == "inferred_hypothesis"
        assert 0 < path["edges_with_relationship_evidence"] < path["edge_count"]


def test_a_path_with_no_bound_hop_is_a_hypothesis(impact):
    none_bound = [
        p for p in supported(impact)
        if p["path_evidence_status"]
        == PathEvidenceStatus.NO_ENDPOINT_BINDING.value
    ]
    for path in none_bound:
        assert path["claim_status"] == "inferred_hypothesis"


def test_claims_never_call_a_hypothesis_source_backed(impact):
    hypothesis_paths = {
        tuple(n["name"] for n in p["entities"])
        for p in supported(impact)
        if p["claim_status"] == "inferred_hypothesis"
    }
    for claim in impact["claims"]:
        if claim["status"] == "source_supported":
            for chain in hypothesis_paths:
                assert chain[-1] not in claim["claim"] or chain[0] not in claim["claim"]


# -- Unique evidence per hop -------------------------------------------


def test_each_hop_has_its_own_evidence_id(impact):
    for path in supported(impact):
        ids = [r.get("evidence_id") for r in path["relationships"]]
        present = [i for i in ids if i]
        assert len(present) == len(set(present)), (
            f"a hop reused another hop's evidence id: {ids}"
        )


def test_distinct_edges_never_share_an_evidence_id(impact):
    by_id: dict[str, set] = {}
    for path in supported(impact):
        for rel in path["relationships"]:
            key = (rel["source"]["id"], rel["rel_type"], rel["target"]["id"])
            if rel.get("evidence_id"):
                by_id.setdefault(rel["evidence_id"], set()).add(key)
    for evidence_id, edges in by_id.items():
        assert len(edges) == 1, (
            f"{evidence_id} is shared by {len(edges)} distinct edges"
        )


# -- Degenerate cases ---------------------------------------------------


def test_no_eligible_path_yields_insufficient_evidence_or_abstention(service):
    body = service.investigate(NO_PATHS, hops=2, max_results=10)
    assert body["answer_status"] in ("abstained", "insufficient_evidence")
    assert supported(body) == []


def test_ambiguous_entity_is_not_silently_selected(service):
    body = service.investigate(AMBIGUOUS, mode="impact", max_results=10)
    assert body["resolved_entity"] is None
    assert len(body["ambiguities"]) >= 2
    assert supported(body) == []


# -- Backward compatibility --------------------------------------------


def test_existing_impact_endpoint_still_works(service):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    client = TestClient(app)
    assert client.post(
        "/investigations/impact", json={"question": "Redwood API"}
    ).status_code == 200
    assert client.get("/health").status_code == 200
    assert client.get("/ambiguities").status_code == 200


def test_retrieval_mode_is_optional_on_the_unified_endpoint():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    client = TestClient(app)
    without = client.post("/investigations", json={"question": "Redwood API"})
    assert without.status_code == 200
    assert without.json()["retrieval_metadata"]["content_method"] == "lexical"
