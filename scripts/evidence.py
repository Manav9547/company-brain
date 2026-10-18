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
    source_quote: str | None = None
    """The exact source sentence, when the quote-first extractor
    wrote one onto the edge. Preferred over any passage recomputed
    at read time, which searches for a window containing both
    endpoints and can land on the wrong sentence."""

    quote_chunk_id: str | None = None
    document_ids: tuple[str, ...] = ()
    source_types: tuple[str, ...] = ()
    document_titles: tuple[str, ...] = ()
    verified: bool = False
    """Set only when a human or a test has confirmed the binding."""

    source_grounded: bool = True
    target_grounded: bool = True
    """Whether each endpoint entity has a span locating it in a chunk.

    An ungrounded entity is one the extractor invented: it has no
    character offsets into any source text. R1 quarantines such
    entities from merges; this carries the same rule into impact, so a
    chain cannot route through something the documents never mention.
    """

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


def supports_impact(claim: Claim, policy=None) -> tuple[bool, list[str]]:
    """Whether this claim may be reported as a potential impact.

    Two conditions, both required: the predicate must be one that can
    carry impact, and the evidence level must be at least
    "extracted, not verified".

    ``policy`` defaults to the production policy, whose impact
    predicates are ``DEPENDENCY_PREDICATES`` and which applies no type
    gate -- so a caller that passes nothing gets exactly the behaviour
    this function has always had. An offline policy may admit a further
    predicate and gate it on entity types; the gate is composed with
    every check below, never in place of one.
    """
    from traversal_policy import get_policy

    policy = get_policy(policy)
    level, reasons = classify(claim)
    rel = (claim.rel_type or "").strip()

    if level not in IMPACT_ELIGIBLE:
        return False, reasons + [f"evidence level {level.value!r} is too weak"]
    if rel not in policy.impact_predicates:
        return False, reasons + [
            f"{rel!r} describes organisation or context, not dependency; "
            f"impact requires one of {sorted(policy.impact_predicates)}"
        ]
    gate = policy.check_types(rel, claim.source_type, claim.target_type)
    if not gate.passes:
        return False, reasons + [
            f"{rel!r} rejected by the {gate.variant!r} entity-type gate: "
            f"{gate.reason}"
        ]
    # An ungrounded endpoint has no span locating it in any document.
    # Day 2 found one such entity ("Cascade FG"). It currently carries
    # only MEMBER_OF edges, so it happens to be harmless -- but that is
    # luck, not a rule. An ungrounded entity must not be able to anchor
    # an impact claim whatever predicate it later acquires.
    ungrounded = [
        name
        for name, grounded in (
            (claim.source_name, claim.source_grounded),
            (claim.target_name, claim.target_grounded),
        )
        if not grounded
    ]
    if ungrounded:
        return False, reasons + [
            f"{', '.join(repr(n) for n in ungrounded)} has no span locating "
            "it in any source document, so it cannot anchor an impact claim"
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
        "source_quote": claim.source_quote,
        "quote_chunk_id": claim.quote_chunk_id,
        "evidence_level": level.value,
        "evidence_reasons": reasons,
        "supports_impact_claim": eligible,
        "source_grounded": claim.source_grounded,
        "target_grounded": claim.target_grounded,
        "provenance": {
            "document_ids": list(claim.document_ids),
            "source_types": list(claim.source_types),
            "document_titles": list(claim.document_titles),
        },
    }


# -- Verifying a claim against the cited source text -------------------
#
# The Day 2 audit found (Oncall SRE)-[OWNS]->(Redwood API) carrying the
# sentence "The Oncall SRE owns the live monitoring dashboard tracking
# Redwood API performance metrics." The cited chunk actually says
#
#     Live monitoring dashboard (owner: Oncall SRE): ...
#
# and mentions "Redwood API" hundreds of characters away, in an
# unrelated synthetic-journey check. Both entities are in the chunk;
# the relationship between them is not. Chunk-level co-occurrence is
# therefore too weak a test -- the binding must be supported at
# sentence level.

# Sentence-ish boundaries. Markdown bullets and newlines end a unit too,
# because these documents are mostly lists rather than prose.
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?;:])\s+|\n+|\s+[-*]\s+")


class BindingVerdict(str, Enum):
    SUPPORTS_BINDING = "supports_binding"
    ENTITIES_NOT_CO_LOCATED = "entities_not_co_located"
    ENTITY_ABSENT = "entity_absent"
    NO_SOURCE_TEXT = "no_source_text"


@dataclass(frozen=True)
class SourceCheck:
    """Whether cited text supports a specific (source, predicate, target)."""

    verdict: BindingVerdict
    source_in_text: bool
    target_in_text: bool
    co_located: bool
    supporting_sentence: str | None = None
    detail: str = ""

    @property
    def supports_binding(self) -> bool:
        return self.verdict is BindingVerdict.SUPPORTS_BINDING


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENTENCE_SPLIT.split(text or "") if s.strip()]


def verify_binding(
    source_name: str, target_name: str, chunk_texts
) -> SourceCheck:
    """Does any cited chunk support this source/target pair in one unit?

    This is a test for **positive evidence**, not a correctness verdict,
    and the asymmetry matters:

    * ``supports_binding`` means the cited text puts both entities in one
      sentence. That is grounds to promote a claim to
      ``source_supported`` -- though the *predicate* may still be wrong,
      which this does not judge.
    * ``entities_not_co_located`` means the text does not directly
      support the pair. It does **not** mean the claim is false. Measured
      on the benchmark graph, 33 of 45 dependency edges fail this check,
      and some of those are correct: ``(Sales)-[PART_OF_SYSTEM]->(Redwood
      Inference)`` is right, but the supporting sentence names the teams
      without repeating the company name.

    So a failure downgrades confidence and flags a claim for review; it
    never removes a claim on its own.
    """
    texts = [t for t in (chunk_texts or []) if t]
    if not texts:
        return SourceCheck(
            BindingVerdict.NO_SOURCE_TEXT, False, False, False,
            detail="no chunk text was reachable for this relationship",
        )

    source_needle = (source_name or "").strip().casefold()
    target_needle = (target_name or "").strip().casefold()
    if not source_needle or not target_needle:
        return SourceCheck(
            BindingVerdict.ENTITY_ABSENT, False, False, False,
            detail="source or target has no name",
        )

    source_seen = target_seen = False
    for text in texts:
        folded = text.casefold()
        source_seen = source_seen or source_needle in folded
        target_seen = target_seen or target_needle in folded
        for sentence in _sentences(text):
            lowered = sentence.casefold()
            if source_needle in lowered and target_needle in lowered:
                return SourceCheck(
                    BindingVerdict.SUPPORTS_BINDING, True, True, True,
                    supporting_sentence=sentence[:400],
                    detail="both entities appear in the same sentence",
                )

    if not source_seen or not target_seen:
        missing = []
        if not source_seen:
            missing.append(f"{source_name!r}")
        if not target_seen:
            missing.append(f"{target_name!r}")
        return SourceCheck(
            BindingVerdict.ENTITY_ABSENT, source_seen, target_seen, False,
            detail=f"not found in the cited text: {', '.join(missing)}",
        )

    return SourceCheck(
        BindingVerdict.ENTITIES_NOT_CO_LOCATED, True, True, False,
        detail=(
            "both entities appear in the cited text but never in the same "
            "sentence, so the text does not support a relationship between "
            "them"
        ),
    )
