"""Evidence levels for graph claims. Pure logic, no database access.

The rule this module exists to enforce: a graph edge is a lead, not a
proof. Day 2's audit found a relationship with a plausible supporting
sentence and the wrong target entity, so "has a fact string" is not
evidence that the fact supports the stated triple.

See docs/evidence-policy.md for the policy this implements.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum

# Semantic values seen in RELATES.rel_type on the benchmark graph.
DEPENDENCY_PREDICATES = frozenset({"DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"})
"""Predicates that can support an impact claim.

DEPENDS_ON   - A needs B; changing B can break A.
PART_OF_SYSTEM - A is a constituent of B; changing B can reach A.
AFFECTS      - A changes B, stated directly in the source.

Deliberately excluded: OWNS, MEMBER_OF and INVOLVES describe who is
responsible or who was present, which routes a question to a person but
says nothing about what breaks. RELATED_TO is excluded by definition.
"""

ORGANISATIONAL_PREDICATES = frozenset({"OWNS", "MEMBER_OF"})
CONTEXTUAL_PREDICATES = frozenset({"INVOLVES"})
GENERIC_PREDICATES = frozenset({"RELATED_TO", "", None})


class EvidenceLevel(str, Enum):
    """How much weight a claim can carry. Ordered weakest to strongest."""

    UNVERIFIABLE = "unverifiable"
    WEAK_CONTEXTUAL = "weak_contextual"
    EXTRACTED_NOT_VERIFIED = "extracted_not_verified"
    SOURCE_SUPPORTED = "source_supported"


# Only a claim at one of these levels may appear as a dependency.
IMPACT_ELIGIBLE = frozenset(
    {EvidenceLevel.EXTRACTED_NOT_VERIFIED, EvidenceLevel.SOURCE_SUPPORTED}
)


# Phrase families found by reading all 85 RELATED_TO facts in the
# benchmark graph. None of them is a dependency statement; they are
# recorded so a fact can be told *why* it is weak rather than just that
# it is. Patterns are deliberately literal -- this is a describer, not
# a classifier that rewrites the graph.
WEAK_FACT_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        r"\b(works?|worked|working)\s+(together|with)\b|\bjointly\b"
        r"|\bcollaborat|\bcoordinat|\bpartners?\s+with\b",
        "describes collaboration, not dependency",
    ),
    (
        r"\b(asks?|asked|asking|inquir\w*|discuss\w*|raises?|raised"
        r"|proposes?|proposed|mentions?|mentioned|notes?\s+that"
        r"|describes?|outlines?|confirms?)\b",
        "describes someone speaking about the target, not a dependency",
    ),
    (
        r"\bcan be part of\b|\bspan(s|ned)?\s+(multiple|a single)\b"
        r"|\bis associated with\b|\bboth\b.*\bmembers?\b",
        "describes co-occurrence in the same document or ticket",
    ),
    (
        r"\breached (on|at|via)\b|\bhandle\s+@|\bcopied on\b",
        "describes a contact channel, not a dependency",
    ),
)

# Explicit dependency language. Measured: none of the 85 RELATED_TO
# facts in the benchmark graph matches any of these.
DEPENDENCY_FACT_PATTERN = re.compile(
    r"\b(depends?\s+on|depend(ing|ent)\s+on|requires?|required\s+by"
    r"|relies\s+on|reliant\s+on|needed\s+by|needs\b|prerequisite"
    r"|breaks?\s+if|fails?\s+if|blocked\s+by|upstream\s+of"
    r"|downstream\s+of)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Claim:
    """One relationship, with everything needed to judge and cite it."""

    source_name: str
    source_type: str
    source_id: str
    target_name: str
    target_type: str
    target_id: str
    rel_type: str | None
    physical_type: str = "RELATES"
    fact: str | None = None
    document_ids: tuple[str, ...] = ()
    source_types: tuple[str, ...] = ()
    document_titles: tuple[str, ...] = ()
    verified: bool = False
    """Set only when a human or a test has confirmed the binding."""

    reasons: tuple[str, ...] = field(default=())

    @property
    def has_provenance(self) -> bool:
        return bool(self.document_ids)

    @property
    def has_fact(self) -> bool:
        return bool(self.fact and self.fact.strip())


def _fact_body(fact: str | None) -> str:
    """The sentence, minus the '(src, PRED, tgt): ' prefix the SDK adds."""
    if not fact:
        return ""
    return fact.split("): ", 1)[-1] if "): " in fact else fact


def describe_weakness(fact: str | None) -> list[str]:
    """Why this fact does not establish a dependency. May be empty."""
    body = _fact_body(fact)
    if not body:
        return []
    return [
        reason
        for pattern, reason in WEAK_FACT_PATTERNS
        if re.search(pattern, body, re.IGNORECASE)
    ]


def states_dependency(fact: str | None) -> bool:
    """True when the sentence itself uses dependency language."""
    return bool(DEPENDENCY_FACT_PATTERN.search(_fact_body(fact)))


def classify(claim: Claim) -> tuple[EvidenceLevel, list[str]]:
    """Assign an evidence level and the reasons for it.

    Order matters: missing provenance disqualifies a claim before its
    predicate is considered, because an uncitable claim cannot be
    checked at all.
    """
    reasons: list[str] = []

    if not claim.has_fact:
        reasons.append("no supporting fact recorded on the edge")
        return EvidenceLevel.UNVERIFIABLE, reasons
    if not claim.has_provenance:
        reasons.append("no source document reachable from this relationship")
        return EvidenceLevel.UNVERIFIABLE, reasons

    rel = (claim.rel_type or "").strip()

    if rel in GENERIC_PREDICATES or not rel:
        reasons.append(
            f"semantic type {rel or '(none)'!r} is generic and cannot "
            "support a dependency claim"
        )
        reasons.extend(describe_weakness(claim.fact))
        if states_dependency(claim.fact):
            reasons.append(
                "the supporting sentence does use dependency language; "
                "a reviewer could reclassify this edge"
            )
        return EvidenceLevel.WEAK_CONTEXTUAL, reasons

    weakness = describe_weakness(claim.fact)
    if weakness and rel not in DEPENDENCY_PREDICATES:
        reasons.append(f"semantic type {rel!r} is not a dependency predicate")
        reasons.extend(weakness)
        return EvidenceLevel.WEAK_CONTEXTUAL, reasons

    if claim.verified:
        reasons.append(
            "a reviewer confirmed the source, predicate and target against "
            "the source document"
        )
        return EvidenceLevel.SOURCE_SUPPORTED, reasons

    reasons.append(
        f"a supporting sentence and source document exist for {rel!r}, "
        "but the entity binding has not been independently verified"
    )
    if weakness:
        reasons.extend(weakness)
    return EvidenceLevel.EXTRACTED_NOT_VERIFIED, reasons


def supports_impact(claim: Claim) -> tuple[bool, list[str]]:
    """Whether this claim may be reported as a potential impact.

    Two conditions, both required: the predicate must be one that can
    carry impact, and the evidence level must be at least
    "extracted, not verified".
    """
    level, reasons = classify(claim)
    rel = (claim.rel_type or "").strip()

    if level not in IMPACT_ELIGIBLE:
        return False, reasons + [f"evidence level {level.value!r} is too weak"]
    if rel not in DEPENDENCY_PREDICATES:
        return False, reasons + [
            f"{rel!r} describes organisation or context, not dependency; "
            f"impact requires one of {sorted(DEPENDENCY_PREDICATES)}"
        ]
    return True, reasons


def claim_to_dict(claim: Claim) -> dict:
    """Serialisable claim, with its level and citation attached."""
    level, reasons = classify(claim)
    eligible, _ = supports_impact(claim)
    return {
        "source": {
            "id": claim.source_id,
            "name": claim.source_name,
            "type": claim.source_type,
        },
        "target": {
            "id": claim.target_id,
            "name": claim.target_name,
            "type": claim.target_type,
        },
        "rel_type": claim.rel_type,
        "physical_type": claim.physical_type,
        "fact": claim.fact,
        "evidence_level": level.value,
        "evidence_reasons": reasons,
        "supports_impact_claim": eligible,
        "provenance": {
            "document_ids": list(claim.document_ids),
            "source_types": list(claim.source_types),
            "document_titles": list(claim.document_titles),
        },
    }
