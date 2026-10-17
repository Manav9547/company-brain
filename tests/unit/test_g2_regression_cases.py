"""The Phase G2.2 regression checklist, in one place.

Section 11 of the plan lists seventeen cases the pilot must not
regress. Several are already covered elsewhere; this module covers
the rest and asserts the whole list explicitly so a reader can see
each one pass by name.

    python -m pytest tests/unit/test_g2_regression_cases.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from relationship_evidence import (  # noqa: E402
    IMPACT_PREDICATES,
    EvidenceStatus,
    QuoteStatus,
    build_evidence,
)
from relationship_evidence_store import (  # noqa: E402
    PROTECTED_GRAPHS,
    EvidenceStore,
    ProtectedGraphError,
)
from sentence_evidence_fallback import find_sentence_evidence  # noqa: E402

CHUNK = (
    "Platform team owns the gateway. PlatformOps runs the pager. "
    "The SREs reviewed it; the SRE on call signed off. "
    "private-installer/cmd/indexer: indexer changed to call origin-mapper. "
    "The indexer depends on origin-mapper for persistence. "
    "Redwood Inference was procured via AWS Marketplace. "
    "Checkout Service does not depend on Payments API. "
    "Billing Service may depend on Payments API later."
)


def ev(quote, subject, obj, predicate="DEPENDS_ON", chunk=CHUNK, **kw):
    return build_evidence(
        chunk_id=kw.pop("chunk_id", "chunk_1"), chunk_text=chunk,
        document_id="doc_1", quote=quote,
        subject_id=kw.pop("subject_id", f"{subject.lower()}__service"),
        subject_name=subject,
        object_id=kw.pop("object_id", f"{obj.lower()}__service"),
        object_name=obj, predicate=predicate, **kw)


# 1. Exact quote round-trip ------------------------------------------


def test_01_exact_quote_round_trip():
    quote = "The indexer depends on origin-mapper for persistence."
    record = ev(quote, "indexer", "origin-mapper")
    assert record.quote_status == QuoteStatus.VALID.value
    assert CHUNK[record.quote_start:record.quote_end] == quote


# 2. Quote absent from the chunk --------------------------------------


def test_02_quote_absent_from_chunk():
    record = ev("The indexer calls the billing gateway.", "indexer",
                "origin-mapper")
    assert record.quote_status == QuoteStatus.INVALID.value
    assert not record.strong_impact_eligible


# 3. Empty quote -------------------------------------------------------


def test_03_empty_quote():
    record = ev("", "indexer", "origin-mapper")
    assert record.quote_status == QuoteStatus.MISSING.value
    assert not record.strong_impact_eligible


# 4. Multiple occurrences for one logical relationship -----------------


def test_04_two_occurrences_get_distinct_ids():
    quote = "The indexer depends on origin-mapper for persistence."
    first = ev(quote, "indexer", "origin-mapper", chunk_id="chunk_1")
    second = ev(quote, "indexer", "origin-mapper", chunk_id="chunk_2")
    assert first.evidence_id != second.evidence_id


# 5. Idempotent rewrite ------------------------------------------------


def test_05_identical_input_is_idempotent():
    quote = "The indexer depends on origin-mapper for persistence."
    assert (ev(quote, "indexer", "origin-mapper").evidence_id
            == ev(quote, "indexer", "origin-mapper").evidence_id)


# 6. Wrong chunk id ----------------------------------------------------


def test_06_a_quote_checked_against_the_wrong_chunk_is_invalid():
    """Citing chunk B for text that lives in chunk A must not pass."""
    other_chunk = "An unrelated paragraph about billing reconciliation."
    record = ev("The indexer depends on origin-mapper for persistence.",
                "indexer", "origin-mapper", chunk=other_chunk,
                chunk_id="chunk_other")
    assert record.quote_status == QuoteStatus.INVALID.value
    assert not record.strong_impact_eligible


# 7 & 8. Path fragments vs genuine prose mentions ----------------------


def test_07_path_prefix_is_not_the_subject():
    quote = ("private-installer/cmd/indexer: indexer changed to call "
             "origin-mapper.")
    record = ev(quote, "private-installer", "origin-mapper", "CALLS")
    assert not record.strong_impact_eligible


def test_08_prose_mention_still_accepted_when_a_path_is_present():
    result = find_sentence_evidence(
        CHUNK, "indexer", "origin-mapper", "DEPENDS_ON")
    assert result.found
    record = ev(result.selected.text, "indexer", "origin-mapper")
    assert record.verification_status == EvidenceStatus.SOURCE_BACKED.value


# 9. Negation ----------------------------------------------------------


def test_09_negated_dependency():
    record = ev("Checkout Service does not depend on Payments API.",
                "Checkout Service", "Payments API")
    assert record.verification_status == EvidenceStatus.CONTRADICTED.value
    assert not record.strong_impact_eligible


# 10. Hypothetical ------------------------------------------------------


def test_10_hypothetical_dependency():
    record = ev("Billing Service may depend on Payments API later.",
                "Billing Service", "Payments API")
    assert record.verification_status == (
        EvidenceStatus.EXTRACTED_NOT_VERIFIED.value)
    assert not record.strong_impact_eligible


# 11. Procurement mislabelled as a dependency ---------------------------


def test_11_procurement_relabelled_as_dependency():
    record = ev("Redwood Inference was procured via AWS Marketplace.",
                "Redwood Inference", "AWS Marketplace", "DEPENDS_ON",
                ambiguous_names={"Redwood Inference"})
    assert not record.strong_impact_eligible


def test_11b_procurement_predicate_is_not_an_impact_predicate():
    assert "PROCURED_VIA" not in IMPACT_PREDICATES


# 12. Unrelated co-occurrence -------------------------------------------


def test_12_unrelated_cooccurrence():
    record = ev("Platform team owns the gateway. PlatformOps runs the pager.",
                "Platform team", "PlatformOps")
    assert not record.strong_impact_eligible


# 13. Cross-type ambiguity ----------------------------------------------


def test_13_redwood_inference_ambiguity_is_preserved():
    record = ev("Redwood Inference was procured via AWS Marketplace.",
                "Redwood Inference", "AWS Marketplace", "PROCURED_VIA",
                ambiguous_names={"Redwood Inference"})
    assert record.entity_identity_status == "ambiguous_type"
    assert record.verification_status == EvidenceStatus.AMBIGUOUS.value


# 14. Substring traps ----------------------------------------------------


@pytest.mark.parametrize("subject,obj", [
    ("SRE", "SREs"),
    ("Platform", "PlatformOps"),
])
def test_14_substring_traps(subject, obj):
    record = ev("The SREs reviewed it; the SRE on call signed off.",
                subject, obj)
    assert not record.strong_impact_eligible


# 15. Eligibility fails closed -------------------------------------------


@pytest.mark.parametrize("field,value", [
    ("quote_status", "invalid"),
    ("endpoint_binding_status", "one_endpoint_only"),
    ("predicate_support_status", "not_supported"),
    ("direction_status", "reversed"),
    ("entity_identity_status", "ambiguous_type"),
    ("verification_status", "extracted_not_verified"),
])
def test_15_breaking_any_dimension_makes_it_ineligible(field, value):
    record = ev("The indexer depends on origin-mapper for persistence.",
                "indexer", "origin-mapper")
    assert record.strong_impact_eligible, "fixture should start eligible"
    setattr(record, field, value)
    assert not record.strong_impact_eligible


# 16. The store cannot target a protected graph --------------------------


def test_16_store_refuses_protected_graphs():
    for name in sorted(PROTECTED_GRAPHS):
        with pytest.raises(ProtectedGraphError):
            EvidenceStore(name)


# 17. SDK custom-attribute propagation -----------------------------------


def test_17_sdk_still_propagates_custom_attributes():
    """The feasibility review rests on this SDK behaviour. If an
    upgrade changes it, the evidence quote stops reaching the graph
    and this test is the warning."""
    from graphrag_sdk.core.models import ExtractedRelation
    from graphrag_sdk.ingestion.extraction_strategies.graph_extraction import (
        GraphExtraction,
    )

    relation = ExtractedRelation(
        source="A", target="B", type="DEPENDS_ON",
        source_chunk_ids=["c1"], attributes={"source_quote": "A depends on B."})
    built = GraphExtraction._relations_to_relationships([relation])
    assert built[0].properties["source_quote"] == "A depends on B."
    assert built[0].type == "RELATES"
    assert built[0].properties["rel_type"] == "DEPENDS_ON"
