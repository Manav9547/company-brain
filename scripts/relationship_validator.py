"""Grade a relationship against its source sentence. No graph writes.

Phase G's bounded fix. Phase F established *endpoint binding* — does a
sentence name both entities. That is a screen, not proof. This module
adds the three checks endpoint binding cannot make:

* **predicate support** — does the sentence actually express this
  predicate, or merely mention the two entities together?
* **direction support** — does it express it in the stated direction?
* **polarity and modality** — "A does not depend on B" and "A may
  depend on B" must never become a positive, confident dependency.

Why a read-time validator rather than better extraction
-------------------------------------------------------
The root cause is upstream. In graphrag_sdk 1.4.0,
``GraphExtraction._relations_to_relationships`` builds each edge's
``fact`` as::

    f"({rel.source}, {rel.type}, {rel.target}): {rel.description}"

``rel.description`` is the model's own prose. Measured on this graph,
**0 of 186** edge facts are a verbatim span of their source chunk, and
the ``spans`` property — which ``ExtractedRelation`` does not even
declare as a field — locates the relationship in only 9 of 177 cases.
So an edge arrives unsupported *by construction*.

Fixing that properly means a custom ``ExtractionStrategy``, which only
takes effect on re-ingestion. Re-ingestion is out of scope, so this
grades what already exists instead, and changes nothing in the graph.

Deterministic and lexical on purpose: no LLM call, so it cannot be
rate-limited, costs nothing, and gives the same answer every run. The
cost is recall — unusual phrasings are graded ``predicate_not_supported``
rather than guessed at. That is the intended direction of error.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum


class EndpointBinding(str, Enum):
    BOTH_IN_SENTENCE = "both_in_sentence"
    ONE_ENDPOINT_ONLY = "one_endpoint_only"
    NEITHER_ENDPOINT = "neither_endpoint"


class PredicateSupport(str, Enum):
    SUPPORTED = "supported"
    """A cue for this predicate appears between or beside the endpoints."""

    NEGATED = "negated"
    """The sentence denies the relationship. Never a positive edge."""

    UNCERTAIN = "uncertain"
    """Modal or proposal language: may, might, planned, proposed."""

    NOT_SUPPORTED = "not_supported"
    """Endpoints co-occur but no cue for this predicate is present."""


class DirectionSupport(str, Enum):
    AS_STATED = "as_stated"
    REVERSED = "reversed"
    UNCLEAR = "unclear"


class EntityIdentity(str, Enum):
    UNAMBIGUOUS = "unambiguous"
    AMBIGUOUS_TYPE = "ambiguous_type"


class ValidationStatus(str, Enum):
    SUPPORTED_BY_EVIDENCE = "supported_by_evidence"
    ENDPOINT_BINDING_ONLY = "endpoint_binding_only"
    PREDICATE_NOT_SUPPORTED = "predicate_not_supported"
    DIRECTION_UNCLEAR = "direction_unclear"
    ENTITY_IDENTITY_AMBIGUOUS = "entity_identity_ambiguous"
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"
    VALIDATOR_ERROR = "validator_error"
    HUMAN_REVIEWED = "human_reviewed"
    """Set only from a recorded human review. Never by this module."""


# Lexical cues per predicate. Conservative: a cue must be a real phrase
# of dependency/membership, not a vague association.
PREDICATE_CUES: dict[str, tuple[str, ...]] = {
    # Inflections matter: "runs without requiring B" is a negated
    # dependency, and missing the gerund would mis-report it as having
    # no cue at all.
    "DEPENDS_ON": (
        r"depend(?:s|ed|ing|ent)?\s+on", r"requir(?:e|es|ed|ing|ement)",
        r"rel(?:y|ies|ied|ying)\s+on", r"reliant\s+on",
        r"need(?:s|ed|ing)?", r"prerequisite", r"block(?:ed|ing)\s+by",
        r"calls?(?:\s+into|\s+out\s+to)?",
        r"invok(?:e|es|ed|ing)", r"quer(?:y|ies|ied|ying)",
        r"writ(?:e|es|ing)\s+to", r"read(?:s|ing)?\s+from",
        r"rout(?:e|es|ed|ing)\s+to",
        r"send(?:s|ing)?\s+requests?\s+to", r"consum(?:e|es|ed|ing)",
        r"arriv(?:e|es|ed|ing)\s+via", r"purchas(?:e|ed|ing)\s+through",
        # "merges build metadata across internal X APIs" states a
        # data dependency: the service cannot produce its output
        # without those sources. Requires the "across"/"from"
        # complement, so a bare "merges" does not match.
        r"merg(?:e|es|ed|ing)\s+(?:\w+\s+){0,3}(?:across|from)",
        r"aggregat(?:e|es|ed|ing)\s+(?:\w+\s+){0,3}(?:across|from)",
        r"procur(?:e|ed|ing)\s+through", r"via",
    ),
    "PART_OF_SYSTEM": (
        r"part\s+of", r"component\s+of", r"belongs?\s+to", r"within",
        r"included\s+in", r"one\s+of\s+the", r"module\s+of", r"endpoint\s+of",
        r"deployment\s+(?:option|sku|tier)", r"offered\s+by", r"provided\s+by",
    ),
    # A direct invocation. Allowlisted for extraction but deliberately
    # not an impact predicate: "A calls B" is a fact about code paths,
    # not a declared runtime dependency.
    "CALLS": (
        r"calls?(?:\s+into|\s+out\s+to)?", r"invok(?:e|es|ed|ing)",
        r"quer(?:y|ies|ied|ying)", r"request(?:s|ed|ing)?\s+from",
        r"sends?\s+requests?\s+to",
    ),
    "PROCURED_VIA": (
        r"procur(?:e|ed|ing)(?:\s+(?:via|through))?",
        r"purchas(?:e|ed|ing)(?:\s+(?:via|through))?",
        r"bought\s+(?:via|through)", r"subscrib(?:e|ed|ing)\s+via",
    ),
    "AFFECTS": (
        r"affects?", r"impacts?", r"changes?", r"breaks?", r"degrades?",
        r"disrupts?", r"causes?", r"triggers?", r"results?\s+in",
        r"leads?\s+to", r"prompts?",
    ),
    "OWNS": (
        r"owns?", r"owner\s+of", r"owned\s+by", r"responsible\s+for",
        r"accountable\s+for", r"maintains?",
    ),
    "MEMBER_OF": (
        r"member\s+of", r"belongs?\s+to", r"works?\s+(?:at|for)",
        r"part\s+of\s+the\s+team", r"on\s+the\s+team",
    ),
}

# Predicates that carry no specific meaning, so nothing can support them.
GENERIC_PREDICATES = frozenset({"RELATED_TO", "INVOLVES", "", None})

NEGATION = re.compile(
    r"\b(?:not|never|no\s+longer|cannot|can't|won't|does\s+not|do\s+not|"
    r"isn't|aren't|without|rather\s+than|instead\s+of|excludes?)\b",
    re.IGNORECASE,
)
MODALITY = re.compile(
    r"\b(?:may|might|could|would|should|propos\w+|planned|plan[s]?\s+to|"
    r"intend\w*|considering|potential\w*|possibl\w*|future|later|"
    r"if\b|unless|tentativ\w*|"
    # Volition and intent. Phase G2.3's gold set found that
    # "Northpeak Analytics wants to purchase Redwood Inference through
    # AWS Marketplace" was graded source_backed: an intention read as
    # a completed fact. With an impact predicate and unambiguous
    # entities the same phrasing reached strong_impact_eligible.
    r"want[s]?\s+to|wish\w*\s+to|hop\w+\s+to|aim[s]?\s+to|"
    r"seek\w*\s+to|look\w*\s+to|expect\w*\s+to|agreed\s+to|"
    r"next\s+steps?|upcoming|plan[s]?\s+for|plan[s]?\s+on|"
    r"plan[s]?\b|plann\w+|plan\w*\s+migration|roadmap|plan\w*\s+upgrade|"
    r"pending|to\s+be\s+confirmed|under\s+review|"
    # Request and recommendation language. The G2.3.1 gold set caught
    # "Please add a guard for non-resumable streams or require
    # explicit caller opt-in" graded as an asserted dependency: a
    # reviewer asking for something that does not exist yet.
    r"please\s+\w+|we\s+should|recommend\w*|suggest\w*|"
    r"consider\s+\w+ing|TODO|needs?\s+to\s+be\s+(?:added|built|created))\b",
    re.IGNORECASE,
)

# Negation only counts when it is near the cue, not anywhere in a long
# sentence: "A depends on B, not C" must stay a positive A->B.
NEGATION_WINDOW = 45


@dataclass
class RelationshipValidation:
    """One graded relationship. Never collapses into a single boolean."""

    source_entity_id: str
    source_entity_name: str
    source_entity_type: str
    predicate: str
    target_entity_id: str
    target_entity_name: str
    target_entity_type: str

    source_document_id: str | None = None
    source_chunk_id: str | None = None
    evidence_text: str | None = None

    endpoint_binding_status: str = EndpointBinding.NEITHER_ENDPOINT.value
    predicate_support_status: str = PredicateSupport.NOT_SUPPORTED.value
    direction_support_status: str = DirectionSupport.UNCLEAR.value
    entity_identity_status: str = EntityIdentity.UNAMBIGUOUS.value
    verification_status: str = ValidationStatus.INSUFFICIENT_EVIDENCE.value

    matched_cue: str | None = None
    review_reason: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def eligible_for_strong_impact(self) -> bool:
        """Only a fully supported, correctly directed claim qualifies.

        Deliberately strict: this gates what may be presented as a
        dependency, and the whole point of Phase G is that a weaker
        bar lets unsupported relationships through.
        """
        return (
            self.verification_status == ValidationStatus.SUPPORTED_BY_EVIDENCE.value
            and self.direction_support_status == DirectionSupport.AS_STATED.value
            and self.predicate_support_status == PredicateSupport.SUPPORTED.value
        )

    def to_dict(self) -> dict:
        return {
            "source": {"id": self.source_entity_id,
                       "name": self.source_entity_name,
                       "type": self.source_entity_type},
            "predicate": self.predicate,
            "target": {"id": self.target_entity_id,
                       "name": self.target_entity_name,
                       "type": self.target_entity_type},
            "source_document_id": self.source_document_id,
            "source_chunk_id": self.source_chunk_id,
            "evidence_text": self.evidence_text,
            "endpoint_binding_status": self.endpoint_binding_status,
            "predicate_support_status": self.predicate_support_status,
            "direction_support_status": self.direction_support_status,
            "entity_identity_status": self.entity_identity_status,
            "verification_status": self.verification_status,
            "matched_cue": self.matched_cue,
            "review_reason": self.review_reason,
            "eligible_for_strong_impact": self.eligible_for_strong_impact,
            "notes": self.notes,
        }


# A name touching a path separator is part of an identifier, not a
# sentence-level mention of the thing. This is what let Phase G read
# "private-installer/cmd/indexer: indexer changed to call origin-mapper"
# as private-installer calling origin-mapper: the path prefix merely
# sat to the left of the cue.
PATH_NEIGHBOUR = frozenset("/\\")


def is_path_fragment(text: str, match: re.Match) -> bool:
    """Is this mention embedded in a path or dotted identifier?"""
    before = text[match.start() - 1] if match.start() > 0 else ""
    after = text[match.end()] if match.end() < len(text) else ""
    if before in PATH_NEIGHBOUR or after in PATH_NEIGHBOUR:
        return True
    # 'module.Thing' is an identifier; 'Thing.' ending a sentence is not.
    return after == "." and match.end() + 1 < len(text) and (
        text[match.end() + 1].isalnum())


def mentions(text: str, name: str, *, allow_path_fragment: bool = True):
    """Word-boundary mention, so 'SRE' does not match inside 'SREs'.

    With ``allow_path_fragment=False`` a name that only ever appears
    inside a path or dotted identifier counts as absent, because a
    filename is not a claim about the thing it names.
    """
    if not text or not name:
        return None
    pattern = rf"(?<!\w){re.escape(name)}(?!\w)"
    for found in re.finditer(pattern, text, re.IGNORECASE):
        if allow_path_fragment or not is_path_fragment(text, found):
            return found
    return None


def _cue_matches(sentence: str, predicate: str):
    """Cues must be whole words.

    Without boundaries 'owns?' matches inside 'downtime' and 'via'
    inside 'trivial', which silently manufactures support for a
    relationship out of unrelated prose.
    """
    for pattern in PREDICATE_CUES.get(predicate, ()):
        bounded = rf"(?<!\w)(?:{pattern})(?!\w)"
        for found in re.finditer(bounded, sentence, re.IGNORECASE):
            yield found


# -- Failure-consequence constructions (Phase D) -----------------------
#
# "pre-upgrade jobs time out and then Helm rolls back" states a causal
# relationship without using a causal verb, so the AFFECTS cue list
# misses it. A reviewer confirmed it as a real technical dependency.
#
# The tempting fix -- treating "and then" as an AFFECTS cue -- would
# make every temporal sequence a causal claim ("the meeting ended and
# then everyone left"). Sequence is not causation.
#
# So the construction is only recognised when all three parts appear
# in subject-to-object order:
#
#   <subject> ... <failure condition> ... <connective> ... <object> ... <state change>
#
# A bare connective proves nothing; a failure on one side followed by
# a remediation on the other is the pattern operational prose actually
# uses for "X broke, so Y reacted". This remains a heuristic: it can
# fire on a coincidental pairing, and it is deliberately narrow rather
# than complete.

CONSEQUENCE_CONNECTIVE = re.compile(
    r"(?<!\w)(?:and\s+then|and\s+so|so\s+that|which\s+(?:causes|caused|"
    r"means|meant|triggers|triggered|forces|forced)|therefore|"
    r"as\s+a\s+result|consequently|resulting\s+in|forcing)(?!\w)",
    re.IGNORECASE,
)

# An abnormal condition on the subject side.
FAILURE_CONDITION = re.compile(
    r"(?<!\w)(?:times?\s+out|timed\s+out|timeout|fail(?:s|ed|ing|ure)?|"
    r"error(?:s|ed)?|crash(?:es|ed|ing)?|hang(?:s|ing)?|stall(?:s|ed)?|"
    r"exceed(?:s|ed)?|breach(?:es|ed)?|exhaust(?:s|ed)?|"
    r"unavailable|unhealthy|degrad(?:es|ed|ation))(?!\w)",
    re.IGNORECASE,
)

# A state change on the object side.
STATE_CHANGE = re.compile(
    r"(?<!\w)(?:roll(?:s|ed|ing)?\s+back|rollback|restart(?:s|ed|ing)?|"
    r"abort(?:s|ed|ing)?|retr(?:y|ies|ied|ying)|revert(?:s|ed|ing)?|"
    r"fail(?:s|ed)?\s+over|failover|shut(?:s)?\s+down|degrad(?:es|ed)|"
    r"stops?|halts?|blocks?|queues?)(?!\w)",
    re.IGNORECASE,
)


def consequence_construction(sentence: str, source_name: str,
                             target_name: str) -> re.Match | None:
    """Match a failure-then-remediation construction, or return None.

    Returns the connective's match so the caller can read direction
    from its position, exactly as it would for an ordinary cue.
    """
    hit_source = mentions(sentence, source_name, allow_path_fragment=False)
    hit_target = mentions(sentence, target_name, allow_path_fragment=False)
    if not (hit_source and hit_target):
        return None
    # Only the subject-before-object arrangement is recognised. The
    # reverse reading is left to the ordinary direction logic rather
    # than being silently accepted here.
    if hit_source.start() >= hit_target.start():
        return None

    for connective in CONSEQUENCE_CONNECTIVE.finditer(sentence):
        if not (hit_source.end() <= connective.start()
                and connective.end() <= hit_target.start()):
            continue
        failure = FAILURE_CONDITION.search(
            sentence, hit_source.end(), connective.start())
        change = STATE_CHANGE.search(sentence, hit_target.end())
        if failure and change:
            return connective
    return None


def has_cue(sentence: str, predicate: str) -> bool:
    """Does this text carry a whole-word cue for this predicate?"""
    return next(_cue_matches(sentence or "", predicate), None) is not None


def has_cue_between(sentence: str, source_name: str, target_name: str,
                    predicate: str) -> bool:
    """Is there a cue *between* the two endpoint mentions?

    This is the arrangement that expresses a directed relation, so it
    identifies the sentence worth grading when several name both
    entities. Without it a weaker sentence can be picked first and a
    valid relationship graded unsupported.
    """
    hit_source = mentions(sentence or "", source_name)
    hit_target = mentions(sentence or "", target_name)
    if not (hit_source and hit_target):
        return False
    low, high = sorted((hit_source.start(), hit_target.start()))
    return any(low < c.start() < high for c in _cue_matches(sentence, predicate))


def validate_relationship(
    *,
    source_name: str,
    target_name: str,
    predicate: str,
    sentence: str | None,
    source_id: str = "",
    target_id: str = "",
    source_type: str = "",
    target_type: str = "",
    document_id: str | None = None,
    chunk_id: str | None = None,
    ambiguous_names: frozenset | set | None = None,
) -> RelationshipValidation:
    """Grade one relationship against one candidate sentence.

    Each dimension is assessed independently and reported separately.
    A failure is never evidence the relationship is false — only that
    this sentence does not establish it.
    """
    ambiguous_names = ambiguous_names or frozenset()
    result = RelationshipValidation(
        source_entity_id=source_id, source_entity_name=source_name,
        source_entity_type=source_type, predicate=predicate,
        target_entity_id=target_id, target_entity_name=target_name,
        target_entity_type=target_type,
        source_document_id=document_id, source_chunk_id=chunk_id,
        evidence_text=sentence,
    )

    # Entity identity is independent of the sentence.
    if source_name in ambiguous_names or target_name in ambiguous_names:
        result.entity_identity_status = EntityIdentity.AMBIGUOUS_TYPE.value
        result.notes.append(
            "a name here maps to more than one entity type; the mention may "
            "belong to a different entity of the same name"
        )

    if not sentence or not sentence.strip():
        result.verification_status = ValidationStatus.INSUFFICIENT_EVIDENCE.value
        result.review_reason = "no candidate sentence was supplied"
        return result

    # Endpoints must be named in prose. A path fragment names a file,
    # not a participant in a relationship.
    hit_source = mentions(sentence, source_name, allow_path_fragment=False)
    hit_target = mentions(sentence, target_name, allow_path_fragment=False)

    if not hit_source and not hit_target:
        result.endpoint_binding_status = EndpointBinding.NEITHER_ENDPOINT.value
        result.verification_status = ValidationStatus.INSUFFICIENT_EVIDENCE.value
        result.review_reason = (
            "neither endpoint is named in the candidate sentence"
        )
        return result
    if not (hit_source and hit_target):
        present = source_name if hit_source else target_name
        result.endpoint_binding_status = EndpointBinding.ONE_ENDPOINT_ONLY.value
        result.verification_status = ValidationStatus.INSUFFICIENT_EVIDENCE.value
        result.review_reason = (
            f"only {present!r} is named; a sentence naming one endpoint "
            "cannot establish a relationship between two"
        )
        return result

    result.endpoint_binding_status = EndpointBinding.BOTH_IN_SENTENCE.value

    # A generic predicate has no cue to look for, by definition.
    if predicate in GENERIC_PREDICATES:
        result.predicate_support_status = PredicateSupport.NOT_SUPPORTED.value
        result.verification_status = ValidationStatus.ENDPOINT_BINDING_ONLY.value
        result.review_reason = (
            f"{predicate!r} is a generic predicate; co-occurrence cannot "
            "establish it"
        )
        return result

    cues = list(_cue_matches(sentence, predicate))
    if not cues and predicate == "AFFECTS":
        # Last resort for AFFECTS only: a failure on the subject side
        # followed by a remediation on the object side. See
        # consequence_construction for why a bare connective is not
        # enough.
        consequence = consequence_construction(
            sentence, source_name, target_name)
        if consequence is not None:
            cues = [consequence]
    if not cues:
        result.predicate_support_status = PredicateSupport.NOT_SUPPORTED.value
        result.verification_status = ValidationStatus.ENDPOINT_BINDING_ONLY.value
        result.review_reason = (
            f"both endpoints appear but no {predicate} cue is present; this "
            "is co-occurrence, not a stated relationship"
        )
        return result

    # Prefer a cue sitting between the two endpoint mentions: that is
    # the arrangement that actually expresses a directed relation.
    low, high = sorted((hit_source.start(), hit_target.start()))
    between = [c for c in cues if low < c.start() < high]
    cue = between[0] if between else cues[0]
    result.matched_cue = cue.group(0)

    window = sentence[max(0, cue.start() - NEGATION_WINDOW): cue.end() + 10]
    if NEGATION.search(window):
        result.predicate_support_status = PredicateSupport.NEGATED.value
        result.verification_status = ValidationStatus.PREDICATE_NOT_SUPPORTED.value
        result.review_reason = (
            "the sentence negates this relationship; it must never be read "
            "as a positive dependency"
        )
        return result

    if MODALITY.search(sentence):
        result.predicate_support_status = PredicateSupport.UNCERTAIN.value
        result.verification_status = ValidationStatus.PREDICATE_NOT_SUPPORTED.value
        result.review_reason = (
            "the sentence is conditional or hypothetical (modal or proposal "
            "language), so the relationship is not asserted as fact"
        )
        return result

    result.predicate_support_status = PredicateSupport.SUPPORTED.value

    # Direction: with the cue between the endpoints, whichever endpoint
    # precedes it is the subject.
    if between:
        if hit_source.start() < cue.start() < hit_target.start():
            result.direction_support_status = DirectionSupport.AS_STATED.value
        elif hit_target.start() < cue.start() < hit_source.start():
            result.direction_support_status = DirectionSupport.REVERSED.value
            result.verification_status = ValidationStatus.DIRECTION_UNCLEAR.value
            result.review_reason = (
                f"the sentence reads {target_name!r} {result.matched_cue} "
                f"{source_name!r} — the reverse of the stated edge"
            )
            return result
        else:
            result.direction_support_status = DirectionSupport.UNCLEAR.value
    else:
        result.direction_support_status = DirectionSupport.UNCLEAR.value
        result.verification_status = ValidationStatus.DIRECTION_UNCLEAR.value
        result.review_reason = (
            "a predicate cue is present but not between the two endpoints, "
            "so the direction cannot be read from the sentence"
        )
        return result

    if result.entity_identity_status == EntityIdentity.AMBIGUOUS_TYPE.value:
        result.verification_status = (
            ValidationStatus.ENTITY_IDENTITY_AMBIGUOUS.value
        )
        result.review_reason = (
            "predicate and direction are supported, but an endpoint name is "
            "cross-type ambiguous, so the entity binding is unresolved"
        )
        return result

    result.verification_status = ValidationStatus.SUPPORTED_BY_EVIDENCE.value
    result.review_reason = (
        f"the sentence states {source_name!r} {result.matched_cue} "
        f"{target_name!r}. Machine-validated against one sentence; this is "
        "NOT a human review."
    )
    return result


def validate_with_fallback(**kwargs) -> RelationshipValidation:
    """Fail closed: any validator error yields a non-eligible result."""
    try:
        return validate_relationship(**kwargs)
    except Exception as exc:  # noqa: BLE001
        result = RelationshipValidation(
            source_entity_id=kwargs.get("source_id", ""),
            source_entity_name=kwargs.get("source_name", ""),
            source_entity_type=kwargs.get("source_type", ""),
            predicate=kwargs.get("predicate", ""),
            target_entity_id=kwargs.get("target_id", ""),
            target_entity_name=kwargs.get("target_name", ""),
            target_entity_type=kwargs.get("target_type", ""),
        )
        result.verification_status = ValidationStatus.VALIDATOR_ERROR.value
        result.review_reason = (
            f"validator raised {type(exc).__name__}; failing closed so the "
            "edge cannot be used for a strong impact claim"
        )
        return result
