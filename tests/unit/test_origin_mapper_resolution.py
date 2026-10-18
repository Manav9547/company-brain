"""One component, three spellings -- and the merges that must not happen.

A release note introduces a single new component and names it three
ways within one document: "the new origin-mapper service", "origin-mapper
microservice" (31 characters later, same sentence region), and plain
"origin-mapper" throughout. Extraction wrote three entities, which split
the dependency chain across two of them and left the second hop
unreachable from the first.

Two rule changes close it, both evidence-anchored:

R2  "microservice" restates the type Service, exactly as "service"
    does, so it is stripped from a Service's name.

R1  Groundedness accepts a *verified mention* -- the name found as
    whole words in the text of a chunk the entity cites -- because the
    evidence extractor records occurrence-level evidence instead of
    character spans, leaving everything it writes span-less.

R1 is the dangerous one, so most of this file is about what it still
refuses. Citing a chunk is not groundedness: the hallucinated
"Checkout Service" cites the same chunk as every real entity in the
smoke graph, and is kept out because its name is not in that chunk.

    python -m pytest tests/unit/test_origin_mapper_resolution.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from entity_resolution import (  # noqa: E402
    EntityRecord,
    canonical_key,
    name_occurs_in,
    propose_merges,
    strip_type_suffix,
)

# Verbatim from dsid_5d54f5f89bbc48a5b06b8dead39729b3, chunk
# 085769ea-54ef-46c0-9ed1-49a77291dc8e.
CHUNK = (
    "the private-installer indexer job to query multiple artifact "
    "registries and cross-reference artifact digests to upstream build "
    "metadata (via the new origin-mapper service). - Adds origin-mapper "
    "microservice (lightweight Go lambda) that merges build metadata "
    "across internal buildkite/jenkins/job-run APIs and returns a "
    "normalized origin statement for")

# The real smoke chunk, verbatim, newlines included. The metadata
# header is the whole point: "Project: Checkout" is followed by the
# line "Service: Authentication", so any matcher that treats a newline
# as a space reads the phrase "Checkout Service" out of two unrelated
# lines and grounds a hallucinated entity on it.
SMOKE_CHUNK = (
    "# Sample Architecture Decision: Checkout Authentication\n\n"
    "Decision ID: DEC-SMOKE-001\nDate: 2026-10-14\nStatus: Accepted\n"
    "Project: Checkout\nService: Authentication\n\n"
    "The fictional Checkout project depends on the Authentication "
    "service for user\nsession validation. The team decided to require "
    "the new token validation\nendpoint before the checkout launch. "
    "Maya Chen owns the Checkout project. The Platform team owns the "
    "Authentication service.")


def service(name: str, *, chunk: str | None = CHUNK) -> EntityRecord:
    """A Service grounded the way the evidence extractor grounds things."""
    verified = ("c1",) if chunk and name_occurs_in(name, chunk) else ()
    return EntityRecord(
        name=name, type="Service", entity_id=name.replace(" ", "_"),
        source_chunk_ids=("c1",), verified_mentions=verified)


# -- the three spellings are one service --------------------------------


@pytest.mark.parametrize("name", [
    "origin-mapper", "origin-mapper service", "origin-mapper microservice",
    "Origin-mapper Service", "origin-mapper microservices",
])
def test_every_spelling_canonicalizes_to_one_key(name):
    assert canonical_key(name, "Service") == ("origin-mapper", "Service")


def test_the_three_entities_merge_into_one_group():
    names = ["origin-mapper", "origin-mapper service",
             "origin-mapper microservice"]
    groups = propose_merges([service(n) for n in names])
    assert len(groups) == 1
    assert {m.name for m in groups[0].members} == set(names)
    # The survivor is the spelling without the redundant type word.
    assert groups[0].canonical_name == "origin-mapper"


def test_each_spelling_is_verbatim_in_the_chunk():
    for name in ("origin-mapper", "origin-mapper service",
                 "origin-mapper microservice"):
        assert name_occurs_in(name, CHUNK), name


# -- what must NOT merge ------------------------------------------------


@pytest.mark.parametrize("other", [
    "origin-mapper worker", "origin-mapper client", "origin-mapper cli",
    "origin-mapper adapter", "private-installer",
])
def test_similarly_named_components_stay_distinct(other):
    """Only words that restate the type come off. "worker" and "client"
    name different components, so they keep their identity."""
    assert canonical_key(other, "Service") != ("origin-mapper", "Service")
    groups = propose_merges([service("origin-mapper"), service(other)])
    assert groups == []


def test_microservice_is_stripped_only_from_a_service():
    """R3's reasoning: a suffix comes off its own type, never another."""
    assert strip_type_suffix("origin-mapper microservice", "Service") == (
        "origin-mapper")
    for other_type in ("Project", "Team", "System", "Component", "Person"):
        assert strip_type_suffix("origin-mapper microservice", other_type) == (
            "origin-mapper microservice")


def test_a_service_actually_called_microservice_keeps_its_name():
    assert strip_type_suffix("microservice", "Service") == "microservice"


def test_different_types_still_never_merge():
    a = service("origin-mapper microservice")
    b = EntityRecord(name="origin-mapper", type="Project", entity_id="p",
                     verified_mentions=("c1",))
    assert propose_merges([a, b]) == []


# -- R1 still refuses to launder an unsupported entity ------------------


def test_citing_a_chunk_is_not_groundedness():
    """The founding counter-example, re-checked against the new rule.

    "Checkout Service" carries source_chunk_ids identical to every real
    entity in the smoke graph. Only the text decides.

    This test first used an invented smoke chunk and passed while the
    implementation was wrong -- see
    ``test_a_line_break_does_not_manufacture_a_name``. SMOKE_CHUNK is
    now the real chunk text, verbatim.
    """
    assert not name_occurs_in("Checkout Service", SMOKE_CHUNK)
    hallucinated = EntityRecord(
        name="Checkout Service", type="Service", entity_id="cs",
        source_chunk_ids=("87e2a3c7",),
        verified_mentions=tuple(
            c for c in ("87e2a3c7",)
            if name_occurs_in("Checkout Service", SMOKE_CHUNK)))
    assert not hallucinated.grounded
    real = EntityRecord(name="Checkout", type="Service", entity_id="c",
                        source_chunk_ids=("87e2a3c7",),
                        verified_mentions=("87e2a3c7",))
    assert real.grounded
    # Both canonicalize to the Service "checkout", so only R1 separates
    # them. The ungrounded one is quarantined, not merged, either way.
    assert canonical_key("Checkout Service", "Service") == real.key
    assert propose_merges([hallucinated, real]) == []


def test_an_ungrounded_duplicate_is_never_merged_into_a_grounded_one():
    grounded = service("origin-mapper")
    ungrounded = EntityRecord(name="origin-mapper microservice",
                              type="Service", entity_id="u",
                              source_chunk_ids=("c1",))
    assert not ungrounded.grounded
    assert propose_merges([grounded, ungrounded]) == []


def test_spans_remain_a_groundedness_signal():
    """The change is additive: span-grounded entities are unaffected."""
    spanned = EntityRecord(
        name="Authentication service", type="Service", entity_id="s",
        spans='{"c1": [{"start": 0, "end": 14}]}')
    assert spanned.grounded
    assert propose_merges([spanned, EntityRecord(
        name="Authentication", type="Service", entity_id="a",
        spans='{"c1": [{"start": 0, "end": 14}]}')])


# -- the verified-mention test is boundary-anchored ---------------------


@pytest.mark.parametrize("name,text,expected", [
    ("API", "a rapid rollout", False),      # 'api' inside 'rapid'
    ("API", "the job metadata API", True),
    ("origin-mapper", "origin-mapperx is other", False),
    ("origin-mapper", "(via the new origin-mapper service)", True),
    ("Ledger", "Ledgerman owns it", False),
    ("origin-mapper service", "origin-mapper  service", True),  # ws runs
    ("", CHUNK, False),
    ("origin-mapper", "", False),
])
def test_name_occurs_in_is_whole_word(name, text, expected):
    assert name_occurs_in(name, text) is expected


def test_a_line_break_does_not_manufacture_a_name():
    """The defect this file originally shipped with.

    The first implementation collapsed all whitespace, newlines
    included, before matching. Against the real smoke chunk that joins

        Project: Checkout
        Service: Authentication

    into "... Project: Checkout Service: Authentication ...", so
    "Checkout Service" -- the hallucinated entity R1 exists to
    quarantine -- came out grounded. The first version of this test
    used an invented one-line chunk and passed anyway.
    """
    assert "Checkout\nService" in SMOKE_CHUNK
    assert not name_occurs_in("Checkout Service", SMOKE_CHUNK)
    # The names that genuinely are on one line still match.
    for real in ("Checkout", "Authentication", "Platform team",
                 "Maya Chen"):
        assert name_occurs_in(real, SMOKE_CHUNK), real


@pytest.mark.parametrize("name,text,expected", [
    ("alpha beta", "alpha beta", True),
    ("alpha beta", "alpha  \t beta", True),      # spaces/tabs flex
    ("alpha beta", "alpha\nbeta", False),        # newline is a boundary
    ("alpha beta", "alpha\\nbeta", False),       # literal backslash-n too
])
def test_only_horizontal_whitespace_is_flexible(name, text, expected):
    assert name_occurs_in(name, text) is expected


def test_a_name_with_regex_metacharacters_is_matched_literally():
    assert name_occurs_in("internal buildkite/jenkins/job-run APIs", CHUNK)
    assert not name_occurs_in("a.c", "abc")


# -- production policy untouched ----------------------------------------


def test_the_production_allowlist_is_unchanged():
    from evidence import DEPENDENCY_PREDICATES
    from retrieval import TRAVERSABLE_REL_TYPES

    assert set(DEPENDENCY_PREDICATES) == {
        "DEPENDS_ON", "PART_OF_SYSTEM", "AFFECTS"}
    assert "CALLS" not in TRAVERSABLE_REL_TYPES
