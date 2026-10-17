"""Evidence records, quote exactness, and the Phase G2 negative cases.

Pure logic; no database. Every adversarial case from the Phase G2
plan has a test here, including the private-installer/Origin-mapper
false positive that Phase G could not reject.

    python -m pytest tests/unit/test_relationship_evidence.py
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
    compute_evidence_id,
    locate_quote,
)

CHUNK = (
    "Release notes for the indexer rollout.\n"
    "The Indexer calls Origin Mapper during release.\n"
    "Checkout Service does not depend on Payments API.\n"
    "Billing Service may depend on Payments API in a future release.\n"
    "private-installer/cmd/indexer: indexer changed to call origin-mapper.\n"
    "Redwood Inference was procured via AWS Marketplace.\n"
    "The SREs reviewed the rollout. Platform team signed off.\n"
)


def ev(quote, subject, obj, predicate="DEPENDS_ON", **kw):
    return build_evidence(
        chunk_id="chunk_1", chunk_text=CHUNK, document_id="doc_1",
        quote=quote, subject_id=kw.pop("subject_id", "s__service"),
        subject_name=subject, object_id=kw.pop("object_id", "o__service"),
        object_name=obj, predicate=predicate, **kw)


# -- Quote exactness ---------------------------------------------------


def test_an_exact_quote_is_located():
    quote = "The Indexer calls Origin Mapper during release."
    assert locate_quote(CHUNK, quote) == (CHUNK.find(quote),
                                          CHUNK.find(quote) + len(quote))


def test_a_quote_that_is_not_in_the_chunk_is_invalid():
    record = ev("The Indexer calls the Payments API.", "Indexer",
                "Payments API")
    assert record.quote_status == QuoteStatus.INVALID.value
    assert record.verification_status == (
        EvidenceStatus.INSUFFICIENT_EVIDENCE.value)
    assert not record.strong_impact_eligible


def test_whitespace_differences_are_not_silently_repaired():
    """Normalising here would hide the mismatch the check exists for."""
    record = ev("The  Indexer  calls  Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="CALLS")
    assert record.quote_status == QuoteStatus.INVALID.value


def test_a_missing_quote_is_never_eligible():
    record = ev("", "Indexer", "Origin Mapper")
    assert record.quote_status == QuoteStatus.MISSING.value
    assert not record.strong_impact_eligible


# -- Stable identity and idempotency ----------------------------------


def test_the_same_occurrence_yields_the_same_id():
    args = ("chunk_1", "s__service", "DEPENDS_ON", "o__service", 10, 40)
    assert compute_evidence_id(*args) == compute_evidence_id(*args)


def test_different_occurrences_yield_different_ids():
    base = ("chunk_1", "s__service", "DEPENDS_ON", "o__service", 10, 40)
    variations = [
        ("chunk_2",) + base[1:],
        base[:1] + ("other__service",) + base[2:],
        base[:2] + ("AFFECTS",) + base[3:],
        base[:4] + (99, 140),
    ]
    ids = {compute_evidence_id(*base)} | {
        compute_evidence_id(*v) for v in variations}
    assert len(ids) == len(variations) + 1


def test_ids_are_not_keyed_on_display_names():
    """Two entities can share a name; ids must come from resolved ids."""
    a = compute_evidence_id("c", "redwood__team", "OWNS", "x", 0, 5)
    b = compute_evidence_id("c", "redwood__service", "OWNS", "x", 0, 5)
    assert a != b


# -- Positive case -----------------------------------------------------


def test_an_explicit_call_is_source_backed():
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="CALLS")
    assert record.quote_status == QuoteStatus.VALID.value
    assert record.verification_status == EvidenceStatus.SOURCE_BACKED.value


def test_calls_is_not_an_impact_predicate():
    """CALLS is allowlisted for extraction but is not, on its own, a
    dependency claim, so it must not drive strong impact."""
    assert "CALLS" not in IMPACT_PREDICATES
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="CALLS")
    assert record.verification_status == EvidenceStatus.SOURCE_BACKED.value
    assert not record.strong_impact_eligible


# -- Negative case 1: the private-installer false positive -------------


def test_a_path_prefix_does_not_become_the_subject():
    """Phase G's known false positive. The caller is 'indexer';
    'private-installer' only precedes the cue as a path fragment."""
    quote = ("private-installer/cmd/indexer: indexer changed to call "
             "origin-mapper.")
    record = ev(quote, "private-installer", "origin-mapper",
                predicate="DEPENDS_ON")
    assert not record.strong_impact_eligible


# -- Negative case 2: negation -----------------------------------------


def test_negation_is_contradicted_not_supported():
    record = ev("Checkout Service does not depend on Payments API.",
                "Checkout Service", "Payments API")
    assert record.verification_status == EvidenceStatus.CONTRADICTED.value
    assert not record.strong_impact_eligible


# -- Negative case 3: hypothetical -------------------------------------


def test_hypothetical_language_is_not_trusted():
    record = ev("Billing Service may depend on Payments API in a future "
                "release.", "Billing Service", "Payments API")
    assert record.verification_status == (
        EvidenceStatus.EXTRACTED_NOT_VERIFIED.value)
    assert not record.strong_impact_eligible


# -- Negative case 4: procurement is not runtime dependency ------------


def test_procurement_is_not_a_dependency():
    record = ev("Redwood Inference was procured via AWS Marketplace.",
                "Redwood Inference", "AWS Marketplace",
                predicate="PROCURED_VIA")
    assert "PROCURED_VIA" not in IMPACT_PREDICATES
    assert not record.strong_impact_eligible


def test_procurement_text_cannot_back_a_dependency_claim():
    """Relabelling the same sentence DEPENDS_ON must not succeed on the
    strength of the word 'via' alone."""
    record = ev("Redwood Inference was procured via AWS Marketplace.",
                "Redwood Inference", "AWS Marketplace",
                predicate="DEPENDS_ON",
                ambiguous_names={"Redwood Inference"})
    assert not record.strong_impact_eligible


# -- Negative case 5: unrelated co-occurrence --------------------------


def test_cooccurrence_in_unrelated_sentences_is_not_a_relationship():
    record = ev("The SREs reviewed the rollout. Platform team signed off.",
                "SREs", "Platform team")
    assert not record.strong_impact_eligible


# -- Negative case 6: cross-type ambiguity -----------------------------


def test_ambiguous_identity_stays_unresolved():
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="CALLS",
                ambiguous_names={"Origin Mapper"})
    assert record.verification_status == EvidenceStatus.AMBIGUOUS.value
    assert not record.strong_impact_eligible


# -- Negative case 7: unknown predicate --------------------------------


def test_an_unknown_predicate_is_quarantined_not_mapped():
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="SOMEHOW_RELATES")
    assert record.verification_status == EvidenceStatus.QUARANTINED.value
    assert not record.strong_impact_eligible
    assert "allowlist" in record.reasons[0]


def test_related_to_is_allowlisted_but_never_impact_eligible():
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="RELATED_TO")
    assert record.verification_status != EvidenceStatus.QUARANTINED.value
    assert not record.strong_impact_eligible


# -- Negative case 8: substring traps ----------------------------------


def test_substring_traps_do_not_bind_endpoints():
    record = ev("The SREs reviewed the rollout. Platform team signed off.",
                "SRE", "Platform")
    assert not record.strong_impact_eligible


# -- Status discipline -------------------------------------------------


def test_nothing_is_human_reviewed_without_a_review():
    for predicate in ("CALLS", "DEPENDS_ON", "RELATED_TO"):
        record = ev("The Indexer calls Origin Mapper during release.",
                    "Indexer", "Origin Mapper", predicate=predicate)
        assert record.verification_status != (
            EvidenceStatus.HUMAN_REVIEWED.value)
        assert record.review_status == "none"


def test_every_record_carries_all_four_dimensions_separately():
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="CALLS")
    payload = record.to_dict()
    for field in ("quote_status", "endpoint_binding_status",
                  "predicate_support_status", "direction_status",
                  "entity_identity_status", "verification_status"):
        assert payload[field], f"{field} is empty"


def test_eligibility_requires_an_impact_predicate():
    record = ev("The Indexer calls Origin Mapper during release.",
                "Indexer", "Origin Mapper", predicate="OWNS")
    assert not record.strong_impact_eligible


@pytest.mark.parametrize("predicate", sorted(IMPACT_PREDICATES))
def test_impact_predicates_still_need_every_other_check(predicate):
    record = ev("The SREs reviewed the rollout. Platform team signed off.",
                "SREs", "Platform team", predicate=predicate)
    assert not record.strong_impact_eligible
