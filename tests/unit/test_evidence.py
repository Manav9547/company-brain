"""Evidence levels and the rules that keep weak links out of impact."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from evidence import (  # noqa: E402
    DEPENDENCY_PREDICATES,
    Claim,
    EvidenceLevel,
    claim_to_dict,
    classify,
    describe_weakness,
    states_dependency,
    supports_impact,
)

DOCS = ("erb:confluence:dsid_1",)


def claim(rel_type="DEPENDS_ON", fact="(A, DEPENDS_ON, B): A requires B.",
          docs=DOCS, verified=False):
    return Claim(
        source_name="A", source_type="Service", source_id="a__service",
        target_name="B", target_type="Service", target_id="b__service",
        rel_type=rel_type, fact=fact, document_ids=docs, verified=verified,
    )


# -- Unverifiable ------------------------------------------------------


@pytest.mark.parametrize("fact", [None, "", "   "])
def test_no_fact_is_unverifiable(fact):
    level, reasons = classify(claim(fact=fact))
    assert level is EvidenceLevel.UNVERIFIABLE
    assert any("no supporting fact" in r for r in reasons)


def test_no_provenance_is_unverifiable():
    level, reasons = classify(claim(docs=()))
    assert level is EvidenceLevel.UNVERIFIABLE
    assert any("no source document" in r for r in reasons)


def test_unverifiable_never_supports_impact():
    ok, _ = supports_impact(claim(docs=()))
    assert ok is False


# -- Weak contextual ---------------------------------------------------


@pytest.mark.parametrize("rel_type", ["RELATED_TO", "", None])
def test_generic_predicates_are_weak(rel_type):
    level, reasons = classify(claim(rel_type=rel_type))
    assert level is EvidenceLevel.WEAK_CONTEXTUAL
    assert any("generic" in r for r in reasons)


def test_related_to_never_supports_impact_even_with_perfect_provenance():
    """The central rule. A fact and a document are not enough."""
    ok, reasons = supports_impact(
        claim(rel_type="RELATED_TO", fact="(A, RELATED_TO, B): A requires B.")
    )
    assert ok is False
    assert any("too weak" in r for r in reasons)


@pytest.mark.parametrize(
    "body,expected_fragment",
    [
        ("Finance Ops and CSM work together to review tokens.", "collaboration"),
        ("Teams jointly handle intake and scoping.", "collaboration"),
        ("Diane Cho inquires about the demo timeline.", "speaking"),
        ("Ravi Menon asks about VPC peering.", "speaking"),
        ("Jonas Reed describes the benchmarking paths.", "speaking"),
        ("Console and billing can be part of a ticket.", "co-occurrence"),
        ("Hosted API and Console span multiple systems.", "co-occurrence"),
        ("Rachel Kim is associated with Redwood.", "co-occurrence"),
        ("Priya can be reached on Slack via the handle @priya.", "contact"),
    ],
)
def test_weak_fact_patterns_from_the_real_corpus(body, expected_fragment):
    """Every example here is a real RELATED_TO fact from the graph."""
    reasons = describe_weakness(f"(A, RELATED_TO, B): {body}")
    assert reasons, f"no weakness detected in {body!r}"
    assert any(expected_fragment in r for r in reasons)


def test_specific_predicate_with_a_collaboration_fact_is_downgraded():
    """A good predicate cannot rescue a fact that says nothing causal."""
    level, _ = classify(
        claim(rel_type="OWNS", fact="(A, OWNS, B): A and B work together.")
    )
    assert level is EvidenceLevel.WEAK_CONTEXTUAL


# -- Extracted, not verified -------------------------------------------


def test_specific_predicate_with_fact_and_docs_is_extracted_not_verified():
    level, reasons = classify(claim())
    assert level is EvidenceLevel.EXTRACTED_NOT_VERIFIED
    assert any("not been independently verified" in r for r in reasons)


def test_extracted_not_verified_supports_impact_for_dependency_predicates():
    for rel_type in sorted(DEPENDENCY_PREDICATES):
        ok, _ = supports_impact(claim(rel_type=rel_type, fact=f"(A, {rel_type}, B): x."))
        assert ok is True, f"{rel_type} should be impact-eligible"


@pytest.mark.parametrize("rel_type", ["OWNS", "MEMBER_OF", "INVOLVES"])
def test_organisational_predicates_never_support_impact(rel_type):
    """Who owns a thing is not what breaks when it changes.

    This is the rule that excludes the Day 2 mis-bound edge
    (Oncall SRE)-[OWNS]->(Redwood API) from impact results.
    """
    ok, reasons = supports_impact(claim(rel_type=rel_type, fact=f"(A, {rel_type}, B): x."))
    assert ok is False
    assert any("not dependency" in r or "too weak" in r for r in reasons)


# -- Source supported --------------------------------------------------


def test_verified_claim_is_source_supported():
    level, reasons = classify(claim(verified=True))
    assert level is EvidenceLevel.SOURCE_SUPPORTED
    assert any("reviewer confirmed" in r for r in reasons)


def test_source_supported_is_never_automatic():
    """Nothing in the graph earns the top level on its own."""
    level, _ = classify(claim(verified=False))
    assert level is not EvidenceLevel.SOURCE_SUPPORTED


def test_verified_flag_cannot_rescue_a_generic_predicate():
    level, _ = classify(claim(rel_type="RELATED_TO", verified=True))
    assert level is EvidenceLevel.WEAK_CONTEXTUAL


# -- Dependency language -----------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "A depends on B.", "A requires B.", "A relies on B.",
        "B is required by A.", "A breaks if B is down.", "A is blocked by B.",
    ],
)
def test_dependency_language_is_detected(body):
    assert states_dependency(f"(A, X, B): {body}") is True


@pytest.mark.parametrize(
    "body",
    [
        "A and B work together.", "A asks about B.",
        "A can be part of a ticket with B.", "A is associated with B.",
    ],
)
def test_non_dependency_language_is_not_detected(body):
    assert states_dependency(f"(A, X, B): {body}") is False


def test_a_generic_edge_whose_fact_states_dependency_is_flagged_for_review():
    """Not auto-promoted -- surfaced so a human can reclassify it."""
    level, reasons = classify(
        claim(rel_type="RELATED_TO", fact="(A, RELATED_TO, B): A depends on B.")
    )
    assert level is EvidenceLevel.WEAK_CONTEXTUAL
    assert any("could reclassify" in r for r in reasons)


# -- Serialisation -----------------------------------------------------


def test_claim_to_dict_carries_citation_and_level():
    data = claim_to_dict(claim())
    assert data["source"]["id"] == "a__service"
    assert data["target"]["id"] == "b__service"
    assert data["rel_type"] == "DEPENDS_ON"
    assert data["physical_type"] == "RELATES"
    assert data["fact"]
    assert data["evidence_level"] == "extracted_not_verified"
    assert data["supports_impact_claim"] is True
    assert data["provenance"]["document_ids"] == list(DOCS)
    assert data["evidence_reasons"]


def test_claim_to_dict_never_invents_absent_metadata():
    data = claim_to_dict(claim())
    assert data["provenance"]["source_types"] == []
    assert data["provenance"]["document_titles"] == []
    assert "timestamp" not in data
    assert "url" not in data
    assert "author" not in data
