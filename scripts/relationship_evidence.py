"""One evidence record per relationship *occurrence*. Pure logic.

Phase G2. Phase G graded relationships after the fact and found the
evidence was never recorded: 0 of 186 edge facts were verbatim, and
134 of 186 span records pointed at the wrong text. This module defines
what should have been captured at extraction time instead.

Why an occurrence, not an edge
------------------------------
Measured against the SDK's own writer (graphrag_sdk 1.4.0): writing the
same logical relationship twice with different evidence leaves **one**
physical edge whose properties are the second write's. The first quote
is gone. ``GraphStore.upsert_relationships`` issues::

    MERGE (a)-[r:RELATES]->(b)
    SET r += item.properties

and special-cases exactly one key, ``source_chunk_ids``, to union
rather than replace. Everything else is overwritten.

So evidence cannot live on the edge. Each occurrence is its own record
with its own stable id, and a logical relationship may have many. One
valid quote certifies one occurrence -- never the merged edge.

Nothing here talks to a database; the store is a separate module.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from relationship_validator import (
    DirectionSupport,
    EndpointBinding,
    EntityIdentity,
    PredicateSupport,
    validate_with_fallback,
)

VALIDATOR_VERSION = "g2.1"

# Only these may ever carry a strong impact claim. Procurement,
# ownership and membership are deliberately absent: buying a service
# through a marketplace is not a runtime dependency on it.
IMPACT_PREDICATES = frozenset({"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"})

# Predicates an occurrence may declare at all. An unknown predicate is
# quarantined, never silently mapped onto DEPENDS_ON.
PREDICATE_ALLOWLIST = frozenset({
    "DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS", "CALLS",
    "OWNS", "MEMBER_OF", "INVOLVES", "PROCURED_VIA", "RELATED_TO",
})


class QuoteStatus(str, Enum):
    VALID = "valid"
    """The quote is an exact contiguous substring of the cited chunk."""

    INVALID = "invalid"
    """A quote was supplied but is not present in the cited chunk."""

    MISSING = "missing"


class EvidenceStatus(str, Enum):
    SOURCE_BACKED = "source_backed"
    EXTRACTED_NOT_VERIFIED = "extracted_not_verified"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    AMBIGUOUS = "ambiguous"
    CONTRADICTED = "contradicted"
    QUARANTINED = "quarantined"
    HUMAN_REVIEWED = "human_reviewed"
    """Set only by a recorded human review action. Never by code."""


@dataclass
class EvidenceRecord:
    """One occurrence. Every status is recorded separately on purpose:
    collapsing them into a single boolean is the defect Phase G found."""

    evidence_id: str
    document_id: str
    chunk_id: str
    source_quote: str
    quote_start: int
    quote_end: int

    subject_entity_id: str
    subject_name: str
    subject_type: str
    predicate: str
    object_entity_id: str
    object_name: str
    object_type: str

    quote_status: str = QuoteStatus.MISSING.value
    endpoint_binding_status: str = EndpointBinding.NEITHER_ENDPOINT.value
    predicate_support_status: str = PredicateSupport.NOT_SUPPORTED.value
    direction_status: str = DirectionSupport.UNCLEAR.value
    entity_identity_status: str = EntityIdentity.UNAMBIGUOUS.value
    verification_status: str = EvidenceStatus.EXTRACTED_NOT_VERIFIED.value

    raw_predicate: str = ""
    raw_subject: str = ""
    raw_object: str = ""
    extraction_model: str = ""
    validator_version: str = VALIDATOR_VERSION
    created_at: str = ""
    review_status: str = "none"
    review_note: str = ""
    reasons: list[str] = field(default_factory=list)

    @property
    def strong_impact_eligible(self) -> bool:
        """Deliberately strict, and fails closed.

        Every clause here corresponds to a defect Phase G measured. A
        record passes only if the predicate can carry impact at all,
        the quote is exact, both endpoints are in that quote, the
        predicate and direction are supported, and identity resolved.
        """
        return (
            self.predicate in IMPACT_PREDICATES
            and self.quote_status == QuoteStatus.VALID.value
            and self.endpoint_binding_status == EndpointBinding.BOTH_IN_SENTENCE.value
            and self.predicate_support_status == PredicateSupport.SUPPORTED.value
            and self.direction_status == DirectionSupport.AS_STATED.value
            and self.entity_identity_status == EntityIdentity.UNAMBIGUOUS.value
            and self.verification_status == EvidenceStatus.SOURCE_BACKED.value
        )

    def to_dict(self) -> dict:
        return {
            "evidence_id": self.evidence_id,
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "source_quote": self.source_quote,
            "quote_start": self.quote_start,
            "quote_end": self.quote_end,
            "subject_entity_id": self.subject_entity_id,
            "subject_name": self.subject_name,
            "subject_type": self.subject_type,
            "predicate": self.predicate,
            "object_entity_id": self.object_entity_id,
            "object_name": self.object_name,
            "object_type": self.object_type,
            "quote_status": self.quote_status,
            "endpoint_binding_status": self.endpoint_binding_status,
            "predicate_support_status": self.predicate_support_status,
            "direction_status": self.direction_status,
            "entity_identity_status": self.entity_identity_status,
            "verification_status": self.verification_status,
            "raw_predicate": self.raw_predicate,
            "raw_subject": self.raw_subject,
            "raw_object": self.raw_object,
            "extraction_model": self.extraction_model,
            "validator_version": self.validator_version,
            "created_at": self.created_at,
            "review_status": self.review_status,
            "review_note": self.review_note,
            "strong_impact_eligible": self.strong_impact_eligible,
            "reasons": list(self.reasons),
        }


def compute_evidence_id(chunk_id: str, subject_id: str, predicate: str,
                        object_id: str, start: int, end: int) -> str:
    """Deterministic, so re-running identical extraction is idempotent.

    Keyed on resolved entity ids and the quote's offsets, never on
    display names: two different entities can share a name, and a name
    can be rewritten by resolution.
    """
    payload = f"{chunk_id}|{subject_id}|{predicate}|{object_id}|{start}:{end}"
    return f"rev_{hashlib.sha256(payload.encode()).hexdigest()[:20]}"


def locate_quote(chunk_text: str, quote: str) -> tuple[int, int] | None:
    """Exact contiguous substring match, no normalisation.

    Normalising whitespace here would hide the mismatch the check
    exists to find, so a quote that differs by so much as a space is
    reported invalid rather than repaired.
    """
    if not quote or not chunk_text:
        return None
    index = chunk_text.find(quote)
    if index < 0:
        return None
    return index, index + len(quote)


def build_evidence(
    *,
    chunk_id: str,
    chunk_text: str,
    document_id: str,
    quote: str,
    subject_id: str,
    subject_name: str,
    object_id: str,
    object_name: str,
    predicate: str,
    subject_type: str = "",
    object_type: str = "",
    ambiguous_names: frozenset | set | None = None,
    extraction_model: str = "",
    created_at: str | None = None,
) -> EvidenceRecord:
    """Validate one extracted occurrence and grade it. Fails closed.

    The order matters: an unknown predicate is quarantined before the
    quote is examined, and an unquotable claim never reaches semantic
    validation. A record only becomes ``source_backed`` when every
    dimension passes.
    """
    reasons: list[str] = []
    normalised = (predicate or "").strip().upper()
    located = locate_quote(chunk_text, quote)
    start, end = located if located else (-1, -1)

    record = EvidenceRecord(
        evidence_id=compute_evidence_id(
            chunk_id, subject_id, normalised, object_id, start, end),
        document_id=document_id, chunk_id=chunk_id,
        source_quote=quote or "", quote_start=start, quote_end=end,
        subject_entity_id=subject_id, subject_name=subject_name,
        subject_type=subject_type, predicate=normalised,
        object_entity_id=object_id, object_name=object_name,
        object_type=object_type,
        raw_predicate=predicate or "", raw_subject=subject_name,
        raw_object=object_name, extraction_model=extraction_model,
        created_at=created_at or datetime.now(timezone.utc).isoformat(),
    )

    if normalised not in PREDICATE_ALLOWLIST:
        record.verification_status = EvidenceStatus.QUARANTINED.value
        record.reasons = [f"predicate {predicate!r} is not on the allowlist"]
        return record

    if not quote:
        record.quote_status = QuoteStatus.MISSING.value
        record.verification_status = EvidenceStatus.INSUFFICIENT_EVIDENCE.value
        record.reasons = ["no source quote was supplied"]
        return record

    if located is None:
        record.quote_status = QuoteStatus.INVALID.value
        record.verification_status = EvidenceStatus.INSUFFICIENT_EVIDENCE.value
        record.reasons = [
            "the quote is not an exact contiguous substring of the cited chunk"
        ]
        return record

    record.quote_status = QuoteStatus.VALID.value

    # Semantic validation runs against the quote alone -- never the
    # whole chunk -- so a cue elsewhere in the document cannot support
    # a claim the quoted sentence does not make.
    verdict = validate_with_fallback(
        source_name=subject_name, target_name=object_name,
        predicate=normalised, sentence=quote,
        source_id=subject_id, target_id=object_id,
        source_type=subject_type, target_type=object_type,
        document_id=document_id, chunk_id=chunk_id,
        ambiguous_names=ambiguous_names,
    )
    record.endpoint_binding_status = verdict.endpoint_binding_status
    record.predicate_support_status = verdict.predicate_support_status
    record.direction_status = verdict.direction_support_status
    record.entity_identity_status = verdict.entity_identity_status
    reasons.append(verdict.review_reason)

    if verdict.predicate_support_status == PredicateSupport.NEGATED.value:
        record.verification_status = EvidenceStatus.CONTRADICTED.value
    elif verdict.entity_identity_status == EntityIdentity.AMBIGUOUS_TYPE.value:
        record.verification_status = EvidenceStatus.AMBIGUOUS.value
    elif verdict.eligible_for_strong_impact:
        record.verification_status = EvidenceStatus.SOURCE_BACKED.value
    else:
        record.verification_status = EvidenceStatus.EXTRACTED_NOT_VERIFIED.value

    record.reasons = reasons
    return record
