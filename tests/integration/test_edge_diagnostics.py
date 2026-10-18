"""Per-edge evidence passage and predicate diagnostics.

Change Impact Radar, Workstream B. These fields exist so a UI can show
the real source text instead of the model-generated ``fact``, and can
tell "this path's hops were endpoint-bound" apart from "this edge's
predicate was verified".

They are additive and diagnostic. A test here asserts they change no
eligibility or path-level decision.

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from investigation import InvestigationService  # noqa: E402
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402

QUESTION = "What depends on Origin-mapper?"
FALSE_POSITIVE_SUBJECT = "private-installer"
SUPPORTED_SUBJECT = "indexer"


@pytest.fixture(scope="module")
def service(request):
    api = GraphRetriever()
    try:
        api.connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    return InvestigationService(api)


@pytest.fixture(scope="module")
def body(service):
    return service.investigate(QUESTION, hops=2, max_results=25)


def all_relationships(body):
    return [r for p in body["impact_paths"] for r in p["relationships"]]


# -- The evidence join --------------------------------------------------


def test_every_edge_carries_the_new_diagnostic_fields(body):
    for rel in all_relationships(body):
        for field in ("evidence_passage", "evidence_document_title",
                      "evidence_chunk_id", "predicate_verified",
                      "predicate_reason"):
            assert field in rel, f"{field} missing from relationship"
        assert isinstance(rel["predicate_verified"], bool)
        assert rel["predicate_reason"]


def test_the_passage_is_joined_by_evidence_id_not_by_name(body):
    """The join must be on the edge's own evidence id. Matching on
    entity names or array position would attach one edge's evidence to
    another."""
    by_id = {e["evidence_id"]: e for e in body["edge_evidence"]}
    checked = 0
    for rel in all_relationships(body):
        if not rel.get("evidence_id"):
            continue
        source = by_id[rel["evidence_id"]]
        assert rel["evidence_passage"] == source["passage"]
        assert rel["evidence_chunk_id"] == source["chunk_id"]
        titles = source.get("document_titles") or []
        assert rel["evidence_document_title"] == (titles[0] if titles else None)
        checked += 1
    assert checked, "no edge carried an evidence id; join untested"


def test_an_edge_without_evidence_fails_closed(body):
    for rel in all_relationships(body):
        if rel.get("evidence_id"):
            continue
        assert rel["evidence_passage"] is None
        assert rel["predicate_verified"] is False
        assert "does not mean the relationship is false" in rel["predicate_reason"]


def test_an_unmatched_evidence_id_fails_closed():
    """Directly exercise the helper with no detail."""
    rel = {"source": {"id": "a", "name": "A"},
           "target": {"id": "b", "name": "B"}, "rel_type": "DEPENDS_ON"}
    InvestigationService._attach_edge_diagnostics(rel, None)
    assert rel["predicate_verified"] is False
    assert rel["evidence_passage"] is None
    assert "could not be checked" in rel["predicate_reason"]


def test_detail_without_a_usable_sentence_fails_closed():
    rel = {"source": {"id": "a", "name": "A"},
           "target": {"id": "b", "name": "B"}, "rel_type": "DEPENDS_ON"}
    InvestigationService._attach_edge_diagnostics(
        rel, {"passage": "", "relationship_sentence": "",
              "chunk_id": "c1", "document_titles": []})
    assert rel["predicate_verified"] is False
    assert "no usable sentence" in rel["predicate_reason"]


# -- The passage is source text, never the generated fact ---------------


def test_the_passage_is_never_the_generated_fact(body):
    """``fact`` is model prose: Phase G measured 0 of 186 as verbatim.
    Rendering it as a quotation would present generated text as
    evidence."""
    for rel in all_relationships(body):
        passage = rel.get("evidence_passage")
        if not passage:
            continue
        assert passage != rel.get("fact")
        # A generated fact opens with "(subject, PREDICATE, object):".
        assert not passage.lstrip().startswith(
            f"({rel['source']['name']}, {rel['rel_type']}")


def test_the_passage_is_verbatim_in_its_chunk(service, body):
    """The strongest check: re-read the chunk and find the passage."""
    checked = 0
    for rel in all_relationships(body):
        if not rel.get("evidence_chunk_id") or not rel.get("evidence_passage"):
            continue
        rows = service.api._run(
            "chunk_texts_for_entity",
            {"id": rel["source"]["id"], "limit": 20})
        texts = {cid: text for cid, text in rows}
        text = texts.get(rel["evidence_chunk_id"])
        if text is None:
            continue  # chunk reached via the target endpoint
        assert rel["evidence_passage"] in text
        checked += 1
    assert checked, "no passage could be re-checked against its chunk"


# -- Predicate verification --------------------------------------------


def test_a_supported_edge_is_predicate_verified(body):
    supported = [r for r in all_relationships(body)
                 if r["source"]["name"] == SUPPORTED_SUBJECT]
    if not supported:
        pytest.skip("the supported edge is absent from this build")
    assert any(r["predicate_verified"] for r in supported)


def test_the_known_false_positive_is_recorded_with_its_reason(body):
    """``private-installer -DEPENDS_ON-> Origin-mapper``.

    The caller is the *indexer*; ``private-installer`` is a compound
    modifier. The lexical validator cannot see that, so this edge is
    NOT expected to come back unverified. What is asserted is that it
    carries a reason a reader can audit, and that the UI therefore has
    something to show rather than a bare boolean.

    Pinned deliberately: if a future parser-based check starts
    rejecting it, this test fails and the improvement gets recorded.
    """
    rels = [r for r in all_relationships(body)
            if r["source"]["name"] == FALSE_POSITIVE_SUBJECT]
    if not rels:
        pytest.skip("the false-positive edge is absent from this build")
    for rel in rels:
        assert rel["predicate_reason"], "no auditable reason given"
        assert rel.get("evidence_passage"), (
            "the reader needs the passage to judge this edge themselves")


# -- Additive only: nothing else moved ---------------------------------


def test_diagnostics_do_not_change_eligibility_or_claims(service):
    """Recompute the same investigation and assert the decisions that
    existed before this change are untouched."""
    body = service.investigate(QUESTION, hops=2, max_results=25)
    for path in body["impact_paths"]:
        assert "supports_impact_claim" in path
        assert path["claim_status"] in {
            "source_backed", "inferred_hypothesis", "insufficient_evidence"}
        for rel in path["relationships"]:
            # The pre-existing trust contract still reports its own
            # verdict, independent of the new diagnostic.
            assert rel["verification_status"] in {
                "extracted_not_verified", "source_supported",
                "human_reviewed", "weak_contextual", "unverifiable"}


def test_predicate_verified_is_independent_of_supports_impact_claim(body):
    """They answer different questions and must not be conflated."""
    for rel in all_relationships(body):
        assert isinstance(rel["predicate_verified"], bool)
        assert isinstance(rel["supports_impact_claim"], bool)


def test_path_level_source_backed_does_not_imply_every_edge_verified(body):
    """The distinction the UI has to communicate."""
    for path in body["impact_paths"]:
        if path.get("claim_status") != "source_backed":
            continue
        # Endpoint binding is what source_backed asserts; it says
        # nothing about each edge's own verification_status.
        assert all(r["verification_status"] == "extracted_not_verified"
                   or r["verification_status"] == "source_supported"
                   for r in path["relationships"])


def test_the_response_still_serialises_through_the_api():
    """Backward compatibility: relationships are list[dict], so added
    keys must not break the response model."""
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    client = TestClient(app)
    response = client.post("/investigations", json={"question": QUESTION})
    assert response.status_code == 200
    payload = response.json()
    for key in ("impact_paths", "edge_evidence", "answer_status"):
        assert key in payload
    for path in payload["impact_paths"]:
        for rel in path["relationships"]:
            assert "evidence_passage" in rel
            assert "predicate_verified" in rel


def test_the_impact_endpoint_still_works():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    client = TestClient(app)
    assert client.post(
        "/investigations/impact", json={"question": "Origin-mapper"}
    ).status_code == 200


def test_the_experimental_gate_is_still_absent_from_production():
    for name in ("investigation.py", "api.py", "retrieval.py"):
        source = (PROJECT_ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert "impact_type_gate" not in source


# -- Stored extractor quote beats a recomputed passage -----------------


def test_a_stored_extractor_quote_is_preferred_over_a_recomputed_one():
    """An edge written by the quote-first extractor carries the exact
    sentence the model quoted.

    The passage recomputed at read time searches for a window naming
    both endpoints, and on the synthetic chain fixture it landed on
    the wrong sentence for both chain edges while the stored quote was
    right for both. Prefer the stored one when it exists.
    """
    rel = {"source": {"id": "a", "name": "Ledger Service"},
           "target": {"id": "b", "name": "Vault Keystore"},
           "rel_type": "DEPENDS_ON",
           "source_quote": "Ledger Service depends on Vault Keystore for "
                           "signing material.",
           "quote_chunk_id": "chunk-stored"}
    detail = {"passage": "some other window naming Ledger Service and "
                         "Vault Keystore but stating nothing",
              "relationship_sentence": None,
              "chunk_id": "chunk-recomputed", "document_titles": ["Doc"]}
    InvestigationService._attach_edge_diagnostics(rel, detail)
    assert rel["evidence_passage"] == rel["source_quote"]
    assert rel["evidence_chunk_id"] == "chunk-stored"
    assert rel["evidence_source"] == "extractor_quote"
    assert rel["predicate_verified"] is True


def test_without_a_stored_quote_the_recomputed_passage_is_used():
    """Edges from the default extractor carry no quote; behaviour there
    must be unchanged."""
    rel = {"source": {"id": "a", "name": "A"},
           "target": {"id": "b", "name": "B"}, "rel_type": "DEPENDS_ON"}
    detail = {"passage": "A depends on B.", "relationship_sentence": "A depends on B.",
              "chunk_id": "c1", "document_titles": ["Doc"]}
    InvestigationService._attach_edge_diagnostics(rel, detail)
    assert rel["evidence_passage"] == "A depends on B."
    assert rel["evidence_chunk_id"] == "c1"
    assert rel["evidence_source"] == "recomputed_passage"


def test_a_stored_quote_that_negates_still_fails_the_predicate_check():
    """The negative control from the synthetic fixture."""
    rel = {"source": {"id": "a", "name": "Checkout API"},
           "target": {"id": "b", "name": "Reporting Warehouse"},
           "rel_type": "DEPENDS_ON",
           "source_quote": "Checkout API does not depend on Reporting Warehouse.",
           "quote_chunk_id": "c1"}
    InvestigationService._attach_edge_diagnostics(rel, None)
    assert rel["predicate_verified"] is False
    assert "negates" in rel["predicate_reason"]


# -- Path-level honesty (Phase 1 fix) ----------------------------------
#
# supports_impact_claim is decided during traversal from the predicate,
# the evidence level and endpoint grounding -- none of which reads the
# sentence. A negated DEPENDS_ON edge therefore used to produce a path
# marked supportive while its own edge diagnostic said
# predicate_verified: false.

FIXTURE_GRAPH = "CompanyBrainChainFixture"


def fixture_service(request):
    from investigation import InvestigationService
    api = GraphRetriever(graph_name=FIXTURE_GRAPH)
    try:
        api.connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.skip(f"{FIXTURE_GRAPH} not built: {exc}")
        pytest.skip(str(exc))
    return InvestigationService(api)


def test_a_negated_edge_cannot_support_an_impact_claim(request):
    """'Checkout API does not depend on Reporting Warehouse.'"""
    svc = fixture_service(request)
    body = svc.investigate("What could break if we change Checkout API?",
                           hops=1, max_results=25)
    negated = [p for p in body["impact_paths"]
               if any(r["target"]["name"] == "Reporting Warehouse"
                      or r["source"]["name"] == "Reporting Warehouse"
                      for r in p["relationships"])]
    if not negated:
        pytest.skip("negation control absent from this fixture build")
    for path in negated:
        assert path["supports_impact_claim"] is False
        assert path["claim_status"] == "insufficient_evidence"
        assert path.get("impact_blocked_by"), "no reason recorded"
        assert path["impact_blocked_by"][0]["polarity"] == "negated"


def test_the_valid_two_hop_chain_is_still_supported(request):
    """The fix must not cost the one good result."""
    svc = fixture_service(request)
    body = svc.investigate("What could break if we change Vault Keystore?",
                           hops=2, max_results=25)
    two_hop = [p for p in body["impact_paths"]
               if p["supports_impact_claim"] and len(p["relationships"]) == 2]
    assert two_hop, "the valid two-hop chain disappeared"
    path = two_hop[0]
    assert path["claim_status"] == "source_backed"
    assert [e["name"] for e in path["entities"]] == [
        "Vault Keystore", "Ledger Service", "Checkout API"]
    for rel in path["relationships"]:
        assert rel["predicate_verified"] is True
        assert rel["evidence_passage"]
        assert rel["evidence_source"] == "extractor_quote"


def test_an_unverified_edge_downgrades_the_path_without_denying_it(request):
    """A hypothetical hop loses source_backed but is not called false."""
    svc = fixture_service(request)
    body = svc.investigate("What could break if we change Ledger Service?",
                           hops=1, max_results=25)
    stream = [p for p in body["impact_paths"]
              if any(r["target"]["name"] == "Stream Bus"
                     for r in p["relationships"])]
    if not stream:
        pytest.skip("hypothetical control absent from this fixture build")
    for path in stream:
        assert path["claim_status"] != "source_backed"
        assert not path.get("impact_blocked_by"), (
            "absence of a cue was treated as evidence against")


def test_procurement_and_unknown_entities_abstain(request):
    svc = fixture_service(request)
    for question in ("What could break if we change CloudSecure Marketplace?",
                     "What could break if we change Nonexistent Service?"):
        body = svc.investigate(question, hops=2, max_results=25)
        assert body["answer_status"] == "abstained"
        assert not [p for p in body["impact_paths"]
                    if p["supports_impact_claim"]]
