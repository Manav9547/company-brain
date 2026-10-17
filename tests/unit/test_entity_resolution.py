"""Canonicalization and alias rules: what merges, and what must not.

The non-merge cases matter more than the merge cases. A wrong merge is
silent and permanent -- it fuses two real things into one and no later
query can tell. A missed merge leaves a visible duplicate.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
SCRIPTS = PROJECT_ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

from entity_resolution import (  # noqa: E402
    EntityRecord,
    canonical_key,
    explain_non_merge,
    find_non_specific,
    find_ungrounded,
    normalize_name,
    propose_merges,
    strip_type_suffix,
)

# A span structure shaped like the one FalkorDB returns.
GROUNDED = '{"chunk-1": [{"start": 0, "end": 8}]}'
UNGROUNDED = None


def ent(name, type_, spans=GROUNDED, **kw):
    return EntityRecord(name=name, type=type_, spans=spans, **kw)


# -- Normalization -----------------------------------------------------


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("Checkout", "checkout"),
        ("  Checkout  ", "checkout"),
        ("CHECKOUT", "checkout"),
        ("Platform  team", "platform team"),
        ("The Checkout", "checkout"),
        ("the  Platform Team", "platform team"),
        ("Checkout.", "checkout"),
        ("'Checkout'", "checkout"),
        ("Authentificatioń", "authentification"),
        ("", ""),
    ],
)
def test_normalize_name(raw, expected):
    assert normalize_name(raw) == expected


def test_normalization_does_not_stem_or_abbreviate():
    """Conservative on purpose: only noise is removed."""
    assert normalize_name("Authentication") != normalize_name("Auth")
    assert normalize_name("Checkout Service") != normalize_name("Checkout")


# -- Type-suffix stripping (R2) ----------------------------------------


@pytest.mark.parametrize(
    "name,type_,expected",
    [
        ("Authentication service", "Service", "authentication"),
        ("Authentication Services", "Service", "authentication"),
        ("Authentication", "Service", "authentication"),
        ("Platform team", "Team", "platform"),
        ("Checkout project", "Project", "checkout"),
        ("DEC-1 decision", "Decision", "dec-1"),
    ],
)
def test_strip_type_suffix_removes_redundant_word(name, type_, expected):
    assert strip_type_suffix(name, type_) == expected


def test_suffix_is_only_stripped_from_its_own_type():
    """'service' comes off a Service, never off a Project."""
    assert strip_type_suffix("Checkout service", "Project") == "checkout service"
    assert strip_type_suffix("Platform team", "Service") == "platform team"


def test_a_name_is_never_stripped_to_nothing():
    """A Service genuinely called 'Service' keeps its name."""
    assert strip_type_suffix("Service", "Service") == "service"
    assert strip_type_suffix("Team", "Team") == "team"


def test_person_names_are_never_suffix_stripped():
    assert strip_type_suffix("Maya Chen", "Person") == "maya chen"


# -- Expected MERGES ---------------------------------------------------


def test_merge_authentication_with_authentication_service():
    """The case from the Day 1 graph: same Service, redundant suffix."""
    entities = [
        ent("Authentication", "Service"),
        ent("Authentication service", "Service"),
    ]
    groups = propose_merges(entities)
    assert len(groups) == 1
    assert {m.name for m in groups[0].members} == {
        "Authentication",
        "Authentication service",
    }
    assert groups[0].canonical_name == "Authentication"


def test_merge_picks_the_shortest_grounded_name_as_canonical():
    groups = propose_merges(
        [
            ent("Platform team", "Team"),
            ent("Platform", "Team"),
        ]
    )
    assert len(groups) == 1
    assert groups[0].canonical_name == "Platform"


@pytest.mark.parametrize(
    "variant",
    ["checkout", "CHECKOUT", "  Checkout ", "The Checkout", "Checkout."],
)
def test_merge_across_casing_whitespace_and_articles(variant):
    groups = propose_merges([ent("Checkout", "Project"), ent(variant, "Project")])
    assert len(groups) == 1, f"{variant!r} should merge with 'Checkout'"


def test_three_variants_collapse_into_one_group():
    groups = propose_merges(
        [
            ent("Authentication", "Service"),
            ent("Authentication service", "Service"),
            ent("the authentication services", "Service"),
        ]
    )
    assert len(groups) == 1
    assert len(groups[0].members) == 3


# -- Expected NON-MERGES -----------------------------------------------


def test_checkout_project_never_merges_with_checkout_service():
    """The documented case. Blocked twice over: type, and evidence."""
    project = ent("Checkout", "Project")
    service = ent("Checkout Service", "Service", spans=UNGROUNDED)

    assert propose_merges([project, service]) == []

    reasons = explain_non_merge(project, service)
    assert any("R3" in r for r in reasons), reasons
    assert any("R1" in r for r in reasons), reasons


def test_same_name_different_type_never_merges_even_when_both_grounded():
    """R3 alone is sufficient; evidence does not override it."""
    a = ent("Checkout", "Project")
    b = ent("Checkout", "Service")
    assert propose_merges([a, b]) == []
    assert any("R3" in r for r in explain_non_merge(a, b))


def test_ungrounded_entity_never_merges_even_with_identical_key():
    """R1: a merge would launder an unsupported claim into a real entity."""
    real = ent("Authentication", "Service")
    invented = ent("Authentication", "Service", spans=UNGROUNDED)
    assert propose_merges([real, invented]) == []
    assert any("R1" in r for r in explain_non_merge(real, invented))


def test_two_ungrounded_entities_do_not_merge_with_each_other():
    groups = propose_merges(
        [
            ent("Ghost", "Service", spans=UNGROUNDED),
            ent("Ghost service", "Service", spans=UNGROUNDED),
        ]
    )
    assert groups == []


@pytest.mark.parametrize(
    "other",
    [
        "Authorization",
        "Authentications",
        "Auth",
        "Authentication v2",
        "Re-authentication",
    ],
)
def test_similar_names_do_not_merge(other):
    """Similarity is explicitly not a merge reason."""
    groups = propose_merges(
        [ent("Authentication", "Service"), ent(other, "Service")]
    )
    assert groups == [], f"{other!r} must not merge with 'Authentication'"


def test_distinct_people_with_shared_surname_do_not_merge():
    groups = propose_merges([ent("Maya Chen", "Person"), ent("Li Chen", "Person")])
    assert groups == []


def test_empty_name_does_not_merge_with_anything():
    groups = propose_merges([ent("", "Service"), ent("Authentication", "Service")])
    assert groups == []


# -- Groundedness ------------------------------------------------------


def test_find_ungrounded_identifies_the_invented_entity():
    entities = [
        ent("Checkout", "Project"),
        ent("Checkout Service", "Service", spans=UNGROUNDED),
        ent("Authentication", "Service"),
    ]
    assert [e.name for e in find_ungrounded(entities)] == ["Checkout Service"]


@pytest.mark.parametrize(
    "spans,grounded",
    [
        ('{"c1": [{"start": 0, "end": 3}]}', True),
        ({"c1": [{"start": 0, "end": 3}]}, True),
        ('{"c1": []}', False),
        ("{}", False),
        (None, False),
        ("", False),
        ("not-json", False),
    ],
)
def test_groundedness_tolerates_the_shapes_falkordb_returns(spans, grounded):
    assert ent("X", "Service", spans=spans).grounded is grounded


def test_canonical_key_is_name_and_type():
    assert canonical_key("Authentication service", "Service") == (
        "authentication",
        "Service",
    )
    assert canonical_key("Checkout", "Project") == ("checkout", "Project")


def test_explain_non_merge_is_empty_for_a_real_merge():
    """No reasons means the pair would merge -- the function's contract."""
    a = ent("Authentication", "Service")
    b = ent("Authentication service", "Service")
    assert explain_non_merge(a, b) == []


# -- R5: non-specific references ---------------------------------------
#
# Found by running R1-R4 over 30 benchmark documents. The rules proposed
# merging a Team called "Team" with one called "The team"; the source
# shows one ran a marketplace walkthrough and the other is an
# engineering team shipping a perf PR. Different groups, same canonical
# form. A name with no distinguishing content cannot justify a merge.


def test_the_false_positive_found_in_the_benchmark_graph():
    """'Team' and 'The team' are different teams and must not merge."""
    a = ent("Team", "Team", description="ran the marketplace walkthrough")
    b = ent("The team", "Team", description="engineering team shipping a PR")
    assert propose_merges([a, b]) == []
    assert any("R5" in r for r in explain_non_merge(a, b))


@pytest.mark.parametrize(
    "name,type_",
    [
        ("Team", "Team"),
        ("the team", "Team"),
        ("customer", "Customer"),
        ("The customer", "Customer"),
        ("service", "Service"),
        ("Users", "Person"),
        ("the system", "Service"),
        ("they", "Person"),
    ],
)
def test_bare_common_nouns_are_not_specific(name, type_):
    assert ent(name, type_).specific is False


@pytest.mark.parametrize(
    "name,type_",
    [
        ("Platform team", "Team"),
        ("Customer Success", "Team"),
        ("Support Ops", "Team"),
        ("Authentication", "Service"),
        ("Maya Chen", "Person"),
        ("Northstar Health Systems", "Customer"),
        ("Redwood Inference", "Service"),
        # Deliberately specific: these are real team and service names
        # here, and blocking them would discard genuine merges.
        ("Support", "Team"),
        ("Platform", "Team"),
        ("Engineering", "Team"),
    ],
)
def test_qualified_names_stay_specific(name, type_):
    """R5 removes bare nouns only; a qualified name is still an identity."""
    assert ent(name, type_).specific is True


def test_two_generic_entities_of_the_same_type_do_not_merge():
    groups = propose_merges(
        [ent("customer", "Customer"), ent("The customer", "Customer")]
    )
    assert groups == []


def test_r5_does_not_block_genuine_merges_found_in_the_data():
    """The other two real merges must still be proposed."""
    hosted = propose_merges(
        [ent("Hosted", "Service"), ent("hosted service", "Service")]
    )
    assert len(hosted) == 1
    assert hosted[0].canonical_name == "Hosted"

    rivera = propose_merges(
        [ent("Tomas Rivera", "Person"), ent("Tom\u00e1s Rivera", "Person")]
    )
    assert len(rivera) == 1


def test_find_non_specific_lists_them_for_review():
    entities = [
        ent("Team", "Team"),
        ent("Platform team", "Team"),
        ent("customer", "Customer"),
    ]
    names = [e.name for e in find_non_specific(entities)]
    assert names == ["customer", "Team"]


def test_non_specific_entities_are_still_grounded_and_kept():
    """R5 blocks merging, it does not delete. The entity stays in the graph."""
    generic = ent("Team", "Team")
    assert generic.grounded is True
    assert generic.specific is False
    assert generic not in find_ungrounded([generic])
