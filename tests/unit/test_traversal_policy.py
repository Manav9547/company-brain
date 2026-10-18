"""Policy isolation: production is unchanged, variant C is reachable only by name.

The point of a policy object is that admitting `CALLS` for an offline
evaluation cannot leak into production. These tests pin both halves:
the production policy still refuses `CALLS` at every one of the four
gates that reject it today, and the evaluation policy admits it only
with the technical-component type gate the evaluation measured.

    python -m pytest tests/unit/test_traversal_policy.py
"""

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
    supports_impact,
)
from impact_type_gate import GateVariant  # noqa: E402
from retrieval import ALL_REL_TYPES, TRAVERSABLE_REL_TYPES, RetrievalError  # noqa: E402
from retrieval import validate_rel_types  # noqa: E402
from traversal_policy import (  # noqa: E402
    EVAL_CALLS_VARIANT_C,
    PRODUCTION,
    PolicyError,
    TraversalPolicy,
    get_policy,
    offline_policies,
    production_policies,
)


def claim(rel_type="DEPENDS_ON", source_type="Service", target_type="Service",
          **kw) -> Claim:
    """A claim strong enough to be impact-eligible on its own merits."""
    defaults = dict(
        source_id="s", source_name="origin-mapper", source_type=source_type,
        target_id="t", target_name="internal buildkite/jenkins/job-run APIs",
        target_type=target_type, rel_type=rel_type,
        fact="(origin-mapper, %s, APIs)" % rel_type,
        source_quote=("origin-mapper microservice (lightweight Go lambda) "
                      "that merges build metadata across internal "
                      "buildkite/jenkins/job-run APIs"),
        quote_chunk_id="085769ea", document_ids=("doc1",),
        source_types=("github",), document_titles=("release note",),
    )
    defaults.update(kw)
    return Claim(**defaults)


# -- 1. production continues rejecting CALLS ----------------------------


def test_production_policy_matches_the_legacy_constants():
    """The guarantee the whole design rests on: production is built
    from the production constants, so it cannot drift from them."""
    assert PRODUCTION.traversable == frozenset(DEPENDENCY_PREDICATES)
    assert PRODUCTION.impact_predicates == frozenset(DEPENDENCY_PREDICATES)
    assert PRODUCTION.type_gates == {}
    assert PRODUCTION.production is True
    assert set(TRAVERSABLE_REL_TYPES) == PRODUCTION.traversable


def test_no_policy_argument_means_production():
    assert get_policy(None) is PRODUCTION


def test_production_rejects_calls_at_the_rel_type_gate():
    assert "CALLS" not in ALL_REL_TYPES
    with pytest.raises(RetrievalError) as exc:
        validate_rel_types(["CALLS"])
    assert "CALLS" in str(exc.value)


def test_production_rejects_calls_at_the_impact_gate():
    ok, reasons = supports_impact(claim(rel_type="CALLS"))
    assert not ok
    assert any("impact requires" in r for r in reasons)


def test_production_rejects_calls_even_when_the_policy_is_named():
    ok, _ = supports_impact(claim(rel_type="CALLS"), PRODUCTION)
    assert not ok


def test_the_only_production_policy_is_production():
    assert production_policies() == ["production"]
    assert offline_policies() == ["eval_calls_variant_c"]


# -- 2 & 7. the policy mechanism is closed, not caller-controlled -------


def test_an_unknown_policy_name_is_refused():
    with pytest.raises(PolicyError):
        get_policy("anything_goes")


def test_an_unregistered_policy_instance_is_refused():
    """The escape hatch that would make this a general mechanism."""
    rogue = TraversalPolicy(
        name="rogue", traversable=frozenset({"CALLS", "RELATED_TO"}),
        impact_predicates=frozenset({"CALLS", "RELATED_TO"}))
    with pytest.raises(PolicyError):
        get_policy(rogue)


def test_a_policy_cannot_name_an_unknown_predicate():
    with pytest.raises(PolicyError):
        TraversalPolicy(name="x", traversable=frozenset({"TELEPORTS"}),
                        impact_predicates=frozenset())


def test_a_policy_cannot_admit_impact_without_traversal():
    with pytest.raises(PolicyError):
        TraversalPolicy(name="x", traversable=frozenset({"DEPENDS_ON"}),
                        impact_predicates=frozenset({"DEPENDS_ON", "CALLS"}))


def test_a_policy_cannot_gate_a_predicate_it_does_not_admit():
    with pytest.raises(PolicyError):
        TraversalPolicy(
            name="x", traversable=frozenset({"DEPENDS_ON"}),
            impact_predicates=frozenset({"DEPENDS_ON"}),
            type_gates={"CALLS": GateVariant.STRICT_ALLOWLIST.value})


def test_unknown_relationship_types_stay_rejected_under_every_policy():
    for universe in (None, sorted(EVAL_CALLS_VARIANT_C.traversable)):
        with pytest.raises(RetrievalError):
            validate_rel_types(["NOT_A_PREDICATE"], universe=universe)


def test_widening_the_universe_does_not_widen_the_default():
    """validate_rel_types is extended, not bypassed: the default
    universe still has no CALLS in it."""
    assert validate_rel_types(["CALLS"], universe=["CALLS"]) == ["CALLS"]
    with pytest.raises(RetrievalError):
        validate_rel_types(["CALLS"])


# -- variant C admits CALLS only behind the type gate -------------------


def test_variant_c_admits_a_component_to_component_call():
    ok, _ = supports_impact(
        claim(rel_type="CALLS", source_type="Pipeline",
              target_type="Service"), EVAL_CALLS_VARIANT_C)
    assert ok


@pytest.mark.parametrize("source_type,target_type,why", [
    ("Role", "Data", "the a1 false edge: auditors -CALLS-> artifact origins"),
    ("Person", "Service", "a person does not call a service in this sense"),
    ("Team", "Component", "organisational, not technical"),
    ("Service", "Data", "Data is supporting, not a component"),
    ("", "Service", "missing type must fail closed"),
    ("Unknown", "Service", "unresolved type must fail closed"),
])
def test_variant_c_rejects_calls_outside_the_type_gate(
        source_type, target_type, why):
    ok, reasons = supports_impact(
        claim(rel_type="CALLS", source_type=source_type,
              target_type=target_type), EVAL_CALLS_VARIANT_C)
    assert not ok, why
    assert any("type gate" in r for r in reasons), reasons


def test_the_gate_applies_to_calls_only():
    """Variant C adds CALLS; it does not re-gate what production
    already admits. Otherwise it could reject a path production
    accepts, which would make it useless as an evaluation of adding
    CALLS."""
    assert EVAL_CALLS_VARIANT_C.gate_for("CALLS") == (
        GateVariant.STRICT_ALLOWLIST.value)
    for predicate in sorted(DEPENDENCY_PREDICATES):
        assert EVAL_CALLS_VARIANT_C.gate_for(predicate) == (
            GateVariant.CURRENT.value)
    # Service -> Data would fail the strict gate, and must still pass
    # for a production predicate.
    ok, _ = supports_impact(
        claim(rel_type="DEPENDS_ON", source_type="Service",
              target_type="Data"), EVAL_CALLS_VARIANT_C)
    assert ok


# -- 5 & 6. source-backed is never sufficient on its own ----------------


def test_being_source_backed_is_not_sufficient_for_an_impact_claim():
    """Requirement 5, stated as what it actually guarantees.

    Each claim below carries a real quote from the corpus and would be
    called "source-backed" by any reading of the word. Each is still
    refused, by a different mechanism. Source-backedness is a
    necessary condition, never a sufficient one.
    """
    cases = [
        # predicate outside the policy's impact set
        (claim(rel_type="RELATED_TO"), PRODUCTION, "predicate"),
        # type gate, for a predicate the policy gates
        (claim(rel_type="CALLS", source_type="Role", target_type="Data"),
         EVAL_CALLS_VARIANT_C, "type gate"),
        # ungrounded endpoint
        (claim(source_grounded=False), PRODUCTION, "grounded"),
        (claim(target_grounded=False), PRODUCTION, "grounded"),
    ]
    for c, policy, _why in cases:
        ok, reasons = supports_impact(c, policy)
        assert not ok, (c.rel_type, reasons)


def test_an_ungrounded_endpoint_blocks_impact_under_every_policy():
    for policy in (PRODUCTION, EVAL_CALLS_VARIANT_C):
        ok, _ = supports_impact(
            claim(rel_type="CALLS", source_type="Pipeline",
                  target_type="Service", source_grounded=False), policy)
        assert not ok


@pytest.mark.parametrize("sentence,why", [
    ("origin-mapper does not call job metadata APIs", "negated"),
    ("origin-mapper may call job metadata APIs next quarter", "hypothetical"),
    ("we should make origin-mapper call job metadata APIs", "request"),
    ("origin-mapper is expected to call job metadata APIs", "volition"),
])
def test_negated_and_hypothetical_edges_stay_blocked(sentence, why):
    """Requirement 6. The validator is upstream of every policy, so a
    policy cannot resurrect a negated or hypothetical edge."""
    from relationship_validator import validate_with_fallback

    verdict = validate_with_fallback(
        source_name="origin-mapper", target_name="job metadata APIs",
        predicate="CALLS", sentence=sentence,
        source_type="Service", target_type="Service")
    assert not verdict.eligible_for_strong_impact, why


# -- the known gap, pinned so it cannot change silently -----------------


def test_the_permission_only_edge_is_a_known_unfixed_gap():
    """A gap this work did NOT close, recorded rather than hidden.

    "minimal privileges for origin-mapper to query job metadata APIs"
    scopes a permission; the CALLS policy evaluation labelled it
    `operational_permission`. The validator reads the cue "query"
    between two bound endpoints and grades it supported, so it is an
    impact claim today -- **in production, as a one-hop path**, not
    because of anything variant C adds.

    No type gate can close this. The permission edge and the genuine
    dependency have identical type signatures:

        origin-mapper (Service) -DEPENDS_ON-> job metadata APIs (Data)
        origin-mapper (Service) -DEPENDS_ON-> internal ... APIs (Data)

    Separating them needs the validator to distinguish a permission
    scope from a data flow, which is a change to relationship
    validation and is out of scope here. This test fails if that
    changes, which is the point.
    """
    permission = claim(
        rel_type="DEPENDS_ON", source_type="Service", target_type="Data",
        target_name="job metadata APIs",
        source_quote=("minimal privileges for origin-mapper to query job "
                      "metadata APIs"))
    genuine = claim(rel_type="DEPENDS_ON", source_type="Service",
                    target_type="Data")
    assert (permission.source_type, permission.target_type) == (
        genuine.source_type, genuine.target_type)
    # Both are admitted today, under production and under variant C.
    for policy in (PRODUCTION, EVAL_CALLS_VARIANT_C):
        assert supports_impact(permission, policy)[0], (
            "known gap changed -- update this test and the report")
        assert supports_impact(genuine, policy)[0]


# -- production constants are untouched by importing any of this --------


def test_importing_the_eval_policy_does_not_move_production_constants():
    import evidence
    import retrieval

    assert set(retrieval.TRAVERSABLE_REL_TYPES) == {
        "AFFECTS", "DEPENDS_ON", "PART_OF_SYSTEM"}
    assert "CALLS" not in retrieval.ALL_REL_TYPES
    assert set(evidence.DEPENDENCY_PREDICATES) == {
        "AFFECTS", "DEPENDS_ON", "PART_OF_SYSTEM"}


def test_no_client_can_select_a_policy():
    """The isolation that matters: the API chooses a policy from
    configuration, and no request field can influence that choice.

    This deliberately does not assert that api.py never mentions a
    policy -- it now resolves one, by design. A field is what a caller
    can actually set, so the check is on the request models.
    """
    import api

    for model_name in ("InvestigationRequest", "ImpactRequest"):
        model = getattr(api, model_name)
        fields = set(model.model_fields)
        assert not {f for f in fields if "policy" in f.lower()}, (
            f"{model_name} exposes a policy field: {sorted(fields)}")
        assert not {f for f in fields if "rel_type" in f.lower()}, (
            f"{model_name} exposes caller-controlled relationship types")
        # Pydantic drops unknown keys, so an injected field never
        # reaches the service in the first place.
        built = model(question="q", **{"policy": "eval_calls_variant_c"}) \
            if "question" in fields else None
        if built is not None:
            assert "policy" not in built.model_dump()


def test_the_api_never_hard_codes_the_evaluation_policy():
    """It must come from configuration, not from a literal in a
    handler."""
    source = (PROJECT_ROOT / "scripts" / "api.py").read_text(encoding="utf-8")
    assert "eval_calls_variant_c" not in source
