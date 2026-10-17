"""Regression tests for the Phase G relationship validator.

One test per way an unsupported relationship can enter the pipeline,
plus the cases that must NOT be rejected. The validator's job is to
separate "this sentence establishes the relationship" from "this
sentence merely mentions both things", and to never turn a denial or
a hypothetical into a confident dependency.

    python -m pytest tests/unit/test_relationship_validator.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from relationship_validator import (  # noqa: E402
    DirectionSupport,
    EndpointBinding,
    EntityIdentity,
    PredicateSupport,
    ValidationStatus,
    mentions,
    validate_relationship,
    validate_with_fallback,
)

# Statuses that mean "not established here". None of them means the
# relationship is false -- absence of evidence is not evidence of
# absence, and the report must never collapse the two.
NOT_ESTABLISHED = {
    ValidationStatus.ENDPOINT_BINDING_ONLY.value,
    ValidationStatus.PREDICATE_NOT_SUPPORTED.value,
    ValidationStatus.DIRECTION_UNCLEAR.value,
    ValidationStatus.ENTITY_IDENTITY_AMBIGUOUS.value,
    ValidationStatus.INSUFFICIENT_EVIDENCE.value,
}


def validate(sentence, source="Checkout Service", target="Payments API",
             predicate="DEPENDS_ON", **kw):
    return validate_relationship(
        source_name=source, target_name=target, predicate=predicate,
        sentence=sentence, **kw)


# -- Case 1: both endpoints absent -------------------------------------


def test_neither_endpoint_in_the_sentence():
    r = validate("The deployment pipeline runs nightly.")
    assert r.endpoint_binding_status == EndpointBinding.NEITHER_ENDPOINT.value
    assert r.verification_status == ValidationStatus.INSUFFICIENT_EVIDENCE.value
    assert not r.eligible_for_strong_impact


def test_an_empty_sentence_is_insufficient_not_false():
    for empty in (None, "", "   "):
        r = validate(empty)
        assert r.verification_status == (
            ValidationStatus.INSUFFICIENT_EVIDENCE.value)


# -- Case 2: only one endpoint present ---------------------------------


def test_only_the_source_is_named():
    r = validate("Checkout Service depends on an upstream provider.")
    assert r.endpoint_binding_status == EndpointBinding.ONE_ENDPOINT_ONLY.value
    assert r.verification_status == ValidationStatus.INSUFFICIENT_EVIDENCE.value
    assert "Checkout Service" in r.review_reason


def test_only_the_target_is_named():
    r = validate("The Payments API was upgraded last quarter.")
    assert r.endpoint_binding_status == EndpointBinding.ONE_ENDPOINT_ONLY.value
    assert not r.eligible_for_strong_impact


def test_a_cue_cannot_rescue_a_missing_endpoint():
    """The P0 defect: a cue plus one endpoint once looked like proof."""
    r = validate("Checkout Service depends on the queue.")
    assert r.verification_status == ValidationStatus.INSUFFICIENT_EVIDENCE.value


# -- Case 3: endpoints present, predicate unsupported ------------------


def test_cooccurrence_alone_does_not_support_a_predicate():
    r = validate("Checkout Service and Payments API were both reviewed "
                 "in the Q3 architecture audit.")
    assert r.endpoint_binding_status == EndpointBinding.BOTH_IN_SENTENCE.value
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value
    assert r.verification_status == ValidationStatus.ENDPOINT_BINDING_ONLY.value
    assert not r.eligible_for_strong_impact


def test_a_generic_predicate_can_never_be_supported():
    """85 RELATED_TO edges exist; none may become a dependency."""
    for predicate in ("RELATED_TO", "INVOLVES"):
        r = validate("Checkout Service depends on Payments API.",
                     predicate=predicate)
        assert r.verification_status == (
            ValidationStatus.ENDPOINT_BINDING_ONLY.value)
        assert not r.eligible_for_strong_impact


def test_the_wrong_predicate_is_not_supported_by_the_right_sentence():
    """A sentence proving OWNS does not prove DEPENDS_ON."""
    sentence = "The Platform team owns Checkout Service and Payments API."
    r = validate(sentence, source="Platform team", predicate="DEPENDS_ON")
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value


# -- Case 4: incorrect direction ---------------------------------------


def test_a_reversed_sentence_is_caught():
    r = validate("Payments API depends on Checkout Service.")
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value
    assert r.direction_support_status == DirectionSupport.REVERSED.value
    assert r.verification_status == ValidationStatus.DIRECTION_UNCLEAR.value
    assert not r.eligible_for_strong_impact


def test_the_correct_direction_passes():
    r = validate("Checkout Service depends on Payments API.")
    assert r.direction_support_status == DirectionSupport.AS_STATED.value
    assert r.verification_status == ValidationStatus.SUPPORTED_BY_EVIDENCE.value
    assert r.eligible_for_strong_impact


def test_a_cue_outside_the_endpoints_leaves_direction_unreadable():
    r = validate("Requires review: Checkout Service, Payments API.")
    assert r.direction_support_status == DirectionSupport.UNCLEAR.value
    assert r.verification_status == ValidationStatus.DIRECTION_UNCLEAR.value


# -- Case 5: ambiguous entity types ------------------------------------


def test_a_cross_type_ambiguous_name_blocks_a_confident_claim():
    r = validate("Redwood API depends on Redwood Inference.",
                 source="Redwood API", target="Redwood Inference",
                 ambiguous_names={"Redwood Inference"})
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value
    assert r.direction_support_status == DirectionSupport.AS_STATED.value
    assert r.entity_identity_status == EntityIdentity.AMBIGUOUS_TYPE.value
    assert r.verification_status == (
        ValidationStatus.ENTITY_IDENTITY_AMBIGUOUS.value)
    assert not r.eligible_for_strong_impact


def test_ambiguity_is_recorded_even_when_the_sentence_is_useless():
    r = validate("Nothing relevant here.", target="Redwood Inference",
                 ambiguous_names={"Redwood Inference"})
    assert r.entity_identity_status == EntityIdentity.AMBIGUOUS_TYPE.value


# -- Case 6: evidence split across sentences must NOT be rejected ------


def test_split_evidence_is_unestablished_not_disproven():
    """The guide's warning: valid relationships must not be blindly
    rejected just because one sentence does not carry the whole claim."""
    r = validate("Checkout Service handles card payments.")
    assert r.verification_status in NOT_ESTABLISHED
    assert r.verification_status != ValidationStatus.PREDICATE_NOT_SUPPORTED.value
    assert "cannot" in r.review_reason or "only" in r.review_reason


def test_a_wider_window_recovers_a_split_relationship():
    """Given both sentences, the same relationship validates. The
    validator is window-limited, not biased against valid edges."""
    window = ("Checkout Service handles card payments. "
              "Checkout Service depends on Payments API for settlement.")
    r = validate(window)
    assert r.verification_status == ValidationStatus.SUPPORTED_BY_EVIDENCE.value


def test_no_status_ever_asserts_a_relationship_is_false():
    sentences = [
        "", "Unrelated text.", "Checkout Service alone.",
        "Checkout Service and Payments API appear together.",
        "Payments API depends on Checkout Service.",
    ]
    for sentence in sentences:
        r = validate(sentence)
        assert r.verification_status != "refuted"
        assert "false" not in r.review_reason.lower()
        assert "does not exist" not in r.review_reason.lower()


# -- Negation ----------------------------------------------------------


@pytest.mark.parametrize("sentence", [
    "Checkout Service does not depend on Payments API.",
    "Checkout Service no longer depends on Payments API.",
    "Checkout Service cannot depend on Payments API.",
    "Checkout Service never requires Payments API.",
    "Checkout Service runs without requiring Payments API.",
])
def test_negation_never_becomes_a_positive_dependency(sentence):
    r = validate(sentence)
    assert r.predicate_support_status == PredicateSupport.NEGATED.value
    assert r.verification_status == (
        ValidationStatus.PREDICATE_NOT_SUPPORTED.value)
    assert not r.eligible_for_strong_impact


def test_negation_of_a_third_party_does_not_void_the_relationship():
    """'A depends on B, not C' is still a positive A->B."""
    r = validate("Checkout Service depends on Payments API, and not on the "
                 "legacy billing gateway that was retired last year.")
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value
    assert r.eligible_for_strong_impact


# -- Conditional and modal language ------------------------------------


@pytest.mark.parametrize("sentence", [
    "Checkout Service may depend on Payments API.",
    "Checkout Service might require Payments API in future.",
    "We plan to make Checkout Service depend on Payments API.",
    "The proposed design has Checkout Service depend on Payments API.",
    "If traffic grows, Checkout Service will require Payments API.",
])
def test_hypothetical_language_stays_uncertain(sentence):
    r = validate(sentence)
    assert r.predicate_support_status == PredicateSupport.UNCERTAIN.value
    assert r.verification_status == (
        ValidationStatus.PREDICATE_NOT_SUPPORTED.value)
    assert not r.eligible_for_strong_impact


# -- Document-level co-occurrence --------------------------------------


def test_names_far_apart_in_one_chunk_do_not_bind():
    """The pf-ebr-003 shape: both names in one chunk, 1738 characters
    apart, in unrelated sections."""
    chunk = ("This document defines the go-live protocol used by Redwood "
             "Inference for enterprise tenant cutovers. " + "Filler. " * 40 +
             "Synthetic journey passes end-to-end: customer to Redwood API "
             "in under one second.")
    r = validate(chunk, source="Redwood API", target="Redwood Inference",
                 predicate="PART_OF_SYSTEM")
    assert r.endpoint_binding_status == EndpointBinding.BOTH_IN_SENTENCE.value
    assert r.verification_status == ValidationStatus.ENDPOINT_BINDING_ONLY.value
    assert not r.eligible_for_strong_impact


# -- Validator failure -------------------------------------------------


def test_the_validator_fails_closed():
    r = validate_with_fallback(source_name="A", target_name="B",
                               predicate="DEPENDS_ON", sentence=object())
    assert r.verification_status == ValidationStatus.VALIDATOR_ERROR.value
    assert not r.eligible_for_strong_impact


def test_a_successful_call_passes_through_the_fallback():
    r = validate_with_fallback(
        source_name="Checkout Service", target_name="Payments API",
        predicate="DEPENDS_ON",
        sentence="Checkout Service depends on Payments API.")
    assert r.verification_status == ValidationStatus.SUPPORTED_BY_EVIDENCE.value


# -- An existing good edge still passes --------------------------------


@pytest.mark.parametrize("predicate,sentence", [
    ("DEPENDS_ON", "Checkout Service relies on Payments API for refunds."),
    ("PART_OF_SYSTEM", "Checkout Service is part of Payments API."),
    ("AFFECTS", "Checkout Service affects Payments API throughput."),
    ("OWNS", "Checkout Service owns Payments API."),
])
def test_well_formed_relationships_are_not_regressed(predicate, sentence):
    r = validate(sentence, predicate=predicate)
    assert r.verification_status == ValidationStatus.SUPPORTED_BY_EVIDENCE.value
    assert r.eligible_for_strong_impact


# -- Word boundaries and reporting -------------------------------------


@pytest.mark.parametrize("sentence,predicate", [
    # 'owns' inside 'downtime', 'via' inside 'trivial', 'needs' inside
    # 'kneads'. Each of these once manufactured support out of prose
    # that says nothing about the relationship.
    ("Checkout Service downtime affected Payments API users.", "OWNS"),
    ("Checkout Service and Payments API had a trivial difference.",
     "DEPENDS_ON"),
    ("Checkout Service withinvalid config broke Payments API.",
     "PART_OF_SYSTEM"),
])
def test_a_cue_must_be_a_whole_word(sentence, predicate):
    r = validate(sentence, predicate=predicate)
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value
    assert r.verification_status == ValidationStatus.ENDPOINT_BINDING_ONLY.value


def test_a_path_fragment_is_not_an_endpoint_mention():
    """Phase G recorded this as a known false positive: the caller is
    'indexer', but 'private-installer' preceded the cue because it is
    part of the path 'private-installer/cmd/indexer'. Phase G2 fixed
    it by requiring endpoints to be named in prose, not inside a path.
    """
    sentence = ("private-installer/cmd/indexer: indexer changed to call "
                "origin-mapper and persist origins into index JSON")
    r = validate(sentence, source="private-installer", target="origin-mapper")
    assert r.verification_status != ValidationStatus.SUPPORTED_BY_EVIDENCE.value
    assert not r.eligible_for_strong_impact


def test_a_prose_mention_still_counts_when_a_path_also_appears():
    """The fix must not reject a name that appears properly as well."""
    sentence = ("See origin-mapper/README. The indexer depends on "
                "origin-mapper for origin persistence.")
    r = validate(sentence, source="indexer", target="origin-mapper")
    assert r.verification_status == ValidationStatus.SUPPORTED_BY_EVIDENCE.value


def test_has_cue_is_boundary_safe():
    from relationship_validator import has_cue

    assert not has_cue("scheduled downtime", "OWNS")
    assert has_cue("the team owns it", "OWNS")
    assert not has_cue("a trivial change", "DEPENDS_ON")
    assert has_cue("delivered via the gateway", "DEPENDS_ON")


def test_mentions_respects_word_boundaries():
    assert mentions("The SRE is oncall", "SRE")
    assert not mentions("The SREs are oncall", "SRE")


def test_every_result_explains_itself():
    for sentence in ["", "Nothing.", "Checkout Service only.",
                     "Checkout Service and Payments API met.",
                     "Payments API depends on Checkout Service.",
                     "Checkout Service depends on Payments API."]:
        r = validate(sentence)
        assert r.review_reason, f"no reason given for {sentence!r}"
        assert r.to_dict()["verification_status"] == r.verification_status


def test_nothing_is_ever_marked_human_reviewed_by_the_validator():
    for sentence in ["Checkout Service depends on Payments API.", "", "x"]:
        r = validate(sentence)
        assert r.verification_status != ValidationStatus.HUMAN_REVIEWED.value
    good = validate("Checkout Service depends on Payments API.")
    assert "NOT a human review" in good.review_reason


# -- Volition and intent (Phase G2.3 gold set) -------------------------


@pytest.mark.parametrize("sentence", [
    "Checkout Service wants to depend on Payments API.",
    "Checkout Service aims to depend on Payments API.",
    "Checkout Service is expected to depend on Payments API.",
    "Checkout Service hopes to depend on Payments API.",
    "Next steps include making Checkout Service depend on Payments API.",
    "Checkout Service is seeking to depend on Payments API.",
])
def test_intent_is_not_an_asserted_dependency(sentence):
    """An intention is not a fact.

    The gold set found 'Northpeak Analytics wants to purchase Redwood
    Inference through AWS Marketplace' graded source_backed, and the
    same phrasing with an impact predicate reached strong impact.
    """
    r = validate(sentence)
    assert r.predicate_support_status == PredicateSupport.UNCERTAIN.value
    assert not r.eligible_for_strong_impact


def test_a_completed_purchase_is_still_asserted():
    """The fix must not swallow genuine past-tense procurement."""
    r = validate("Northpeak Analytics purchased Redwood Inference through "
                 "AWS Marketplace.",
                 source="Northpeak Analytics", target="AWS Marketplace",
                 predicate="PROCURED_VIA")
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value


def test_plain_present_tense_remains_asserted():
    r = validate("Checkout Service depends on Payments API.")
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value
    assert r.eligible_for_strong_impact


# -- Request language (Phase G2.3.1 gold set) --------------------------


@pytest.mark.parametrize("sentence", [
    "Please add a guard so Checkout Service depends on Payments API.",
    "We should make Checkout Service depend on Payments API.",
    "I recommend Checkout Service depend on Payments API.",
    "Consider making Checkout Service depend on Payments API.",
])
def test_a_request_is_not_an_asserted_dependency(sentence):
    """Asking for something is not reporting that it exists."""
    r = validate(sentence)
    assert r.predicate_support_status == PredicateSupport.UNCERTAIN.value
    assert not r.eligible_for_strong_impact


def test_request_language_does_not_swallow_plain_assertions():
    r = validate("Checkout Service depends on Payments API.")
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value
    assert r.eligible_for_strong_impact


# -- Failure-consequence constructions (Phase D) -----------------------


def affects(sentence, source="pre-upgrade jobs", target="Helm"):
    return validate(sentence, source=source, target=target,
                    predicate="AFFECTS")


def test_the_reviewer_confirmed_causal_sequence_is_supported():
    """pre-upgrade jobs (Process) -AFFECTS-> Helm (Service).

    Confirmed by a human reviewer as a technical causal sequence. The
    AFFECTS cue list contains only explicit causal verbs, so this
    phrasing was refused before Phase D.
    """
    r = affects("pre-upgrade jobs time out and then Helm rolls back")
    assert r.predicate_support_status == PredicateSupport.SUPPORTED.value
    assert r.direction_support_status == DirectionSupport.AS_STATED.value
    assert r.eligible_for_strong_impact


def test_a_bare_temporal_sequence_is_not_causation():
    """The whole point of the narrow rule: sequence is not cause."""
    r = validate("The meeting ended and then everyone left",
                 source="meeting", target="everyone", predicate="AFFECTS")
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value
    assert not r.eligible_for_strong_impact


def test_a_connective_without_a_failure_is_not_enough():
    r = affects("pre-upgrade jobs complete and then Helm proceeds")
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value


def test_a_failure_without_a_state_change_is_not_enough():
    r = affects("pre-upgrade jobs time out and then Helm logs it")
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value


def test_the_reversed_arrangement_is_not_accepted():
    """'Helm rolls back and then jobs time out' does not state that
    the jobs affected Helm."""
    r = affects("Helm rolls back and then pre-upgrade jobs time out")
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value
    assert not r.eligible_for_strong_impact


def test_unrelated_events_in_one_sentence_are_not_linked():
    r = affects("pre-upgrade jobs time out. Separately Helm rolls back")
    assert not r.eligible_for_strong_impact


def test_a_conditional_consequence_is_not_an_asserted_dependency():
    r = affects("If pre-upgrade jobs time out then Helm rolls back")
    assert not r.eligible_for_strong_impact


def test_a_hedged_consequence_is_not_asserted():
    r = affects("pre-upgrade jobs may time out and then Helm rolls back")
    assert r.predicate_support_status == PredicateSupport.UNCERTAIN.value
    assert not r.eligible_for_strong_impact


def test_a_negated_consequence_is_not_asserted():
    r = affects("pre-upgrade jobs do not time out and then Helm rolls back")
    assert not r.eligible_for_strong_impact


def test_the_construction_only_applies_to_affects():
    """A causal sequence does not establish a runtime dependency."""
    r = validate("pre-upgrade jobs time out and then Helm rolls back",
                 source="pre-upgrade jobs", target="Helm",
                 predicate="DEPENDS_ON")
    assert r.predicate_support_status == PredicateSupport.NOT_SUPPORTED.value


def test_explicit_causal_verbs_still_work():
    for sentence in (
        "pre-upgrade jobs affect Helm directly.",
        "pre-upgrade jobs cause Helm to roll back.",
        "pre-upgrade jobs trigger Helm rollback.",
    ):
        assert affects(sentence).predicate_support_status == (
            PredicateSupport.SUPPORTED.value), sentence


def test_consequence_construction_requires_both_endpoints():
    from relationship_validator import consequence_construction

    assert consequence_construction(
        "pre-upgrade jobs time out and then Helm rolls back",
        "pre-upgrade jobs", "Helm") is not None
    assert consequence_construction(
        "pre-upgrade jobs time out and then it rolls back",
        "pre-upgrade jobs", "Helm") is None
