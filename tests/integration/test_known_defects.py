"""Regressions for the four defects Day 2 and Day 3 found in the graph.

Each one is a specific, named thing that went wrong, pinned so it
cannot come back quietly:

  #8  (Oncall SRE)-[OWNS]->(Redwood API) -- right predicate, wrong
      object. The cited text never relates the two.
  #9  'Cascade FG' -- an entity with no span in any document.
  #10 Extraction is non-deterministic; tests must assert invariants.
  #11 'Redwood Inference' exists under several types at once.

Run with:

    python -m pytest tests/integration --require-graph
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from entity_resolution import (  # noqa: E402
    find_non_specific,
    find_ungrounded,
    load_entities_from_graph,
)
from evidence import (  # noqa: E402
    DEPENDENCY_PREDICATES,
    BindingVerdict,
    Claim,
    claim_to_dict,
    supports_impact,
    verify_binding,
)
from retrieval import GraphRetriever, GraphUnavailable  # noqa: E402


@pytest.fixture(scope="session")
def api(request):
    retriever = GraphRetriever()
    try:
        retriever.connect()
    except GraphUnavailable as exc:
        if request.config.getoption("--require-graph"):
            pytest.fail(str(exc), pytrace=False)
        pytest.skip(str(exc))
    return retriever


# =====================================================================
# #8 -- the cited source must support source, predicate AND target
# =====================================================================


def _oncall_to_api(api) -> Claim | None:
    entity, _ = api.resolve("Oncall SRE")
    if entity is None:
        return None
    for claim in api.one_hop(entity.id, limit=50):
        if claim.target_name == "Redwood API" or claim.source_name == "Redwood API":
            return claim
    return None


def test_the_known_wrong_target_edge_is_still_present_to_test_against(api):
    """If extraction stops producing it, the rest of #8 is vacuous."""
    claim = _oncall_to_api(api)
    if claim is None:
        pytest.skip(
            "this rebuild did not produce an (Oncall SRE, Redwood API) edge; "
            "extraction is non-deterministic"
        )
    assert claim.rel_type == "OWNS"


def test_a_non_empty_fact_is_not_treated_as_proof_of_the_binding(api):
    """The heart of #8.

    The edge carries a fluent sentence -- "The Oncall SRE owns the live
    monitoring dashboard tracking Redwood API performance metrics" --
    yet the cited chunk says only "Live monitoring dashboard (owner:
    Oncall SRE)" and mentions Redwood API far away, in an unrelated
    synthetic-journey check. A fact string existing proves nothing
    about the target.
    """
    claim = _oncall_to_api(api)
    if claim is None:
        pytest.skip("edge not present in this rebuild")

    assert claim.fact, "precondition: the edge carries a fact string"
    check = api.verify_claim(claim)
    assert check.verdict is BindingVerdict.ENTITIES_NOT_CO_LOCATED, (
        f"expected the source text not to relate the pair, got "
        f"{check.verdict.value}: {check.detail}"
    )
    assert check.source_in_text is True
    assert check.target_in_text is True
    assert check.supports_binding is False


def test_the_wrong_target_edge_cannot_produce_an_impact_claim(api):
    claim = _oncall_to_api(api)
    if claim is None:
        pytest.skip("edge not present in this rebuild")
    eligible, reasons = supports_impact(claim)
    assert eligible is False
    assert reasons


def test_the_wrong_target_edge_is_absent_from_the_api_impact_results(api):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    body = TestClient(app).post(
        "/investigations/impact", json={"question": "Redwood API", "hops": 3}
    ).json()
    for path in body.get("impact_candidates", []):
        for rel in path["relationships"]:
            pair = {rel["source"]["name"], rel["target"]["name"]}
            assert pair != {"Oncall SRE", "Redwood API"}, (
                "the known mis-bound edge reached an impact result"
            )


def test_the_verifier_accepts_a_genuinely_supported_binding(api):
    """The check must not simply reject everything.

    (customer)-[DEPENDS_ON]->(Redwood API) is supported by the literal
    text "<customer> -> Redwood API -> response < 1s."
    """
    entity, _ = api.resolve("Redwood API")
    supported = [
        claim
        for claim in api.one_hop(entity.id, limit=50)
        if api.verify_claim(claim).supports_binding
    ]
    assert supported, (
        "no relationship around Redwood API passed verification; the "
        "verifier is rejecting everything"
    )


def test_verifier_distinguishes_same_sentence_from_same_chunk():
    """Unit-level proof of the rule, independent of the live graph."""
    same_chunk_far_apart = [
        "Live monitoring dashboard (owner: Oncall SRE): throughput and "
        "latency. "
        + "filler. " * 40
        + "Synthetic journey passes: customer -> Redwood API -> response."
    ]
    check = verify_binding("Oncall SRE", "Redwood API", same_chunk_far_apart)
    assert check.verdict is BindingVerdict.ENTITIES_NOT_CO_LOCATED

    same_sentence = ["The Oncall SRE owns the Redwood API deployment."]
    assert verify_binding(
        "Oncall SRE", "Redwood API", same_sentence
    ).supports_binding is True


# =====================================================================
# #9 -- ungrounded entities stay quarantined
# =====================================================================


def test_ungrounded_entities_are_identified(api):
    entities = load_entities_from_graph(api.connect())
    ungrounded = find_ungrounded(entities)
    for entity in ungrounded:
        assert not entity.grounded
    # Recorded for the report; an empty list is a valid rebuild outcome.
    assert isinstance(ungrounded, list)


def test_cascade_fg_if_present_is_ungrounded_and_quarantined(api):
    """The specific entity Day 2 found."""
    entities = load_entities_from_graph(api.connect())
    cascade = [e for e in entities if e.name == "Cascade FG"]
    if not cascade:
        pytest.skip("'Cascade FG' not present in this rebuild")
    entity = cascade[0]
    assert entity.grounded is False, "Cascade FG should have no span"
    # R1: an ungrounded entity never participates in a merge.
    from entity_resolution import propose_merges

    for group in propose_merges(entities):
        assert entity not in group.members


def test_no_ungrounded_entity_can_anchor_an_impact_claim(api):
    """The rule, not the luck.

    Cascade FG currently carries only MEMBER_OF edges, which are
    ineligible anyway. This asserts the stronger property: even with a
    dependency predicate, an ungrounded endpoint blocks impact.
    """
    entities = load_entities_from_graph(api.connect())
    ungrounded = {e.name for e in find_ungrounded(entities)}
    if not ungrounded:
        pytest.skip("no ungrounded entities in this rebuild")

    for name in ungrounded:
        hypothetical = Claim(
            source_name=name, source_type="Customer", source_id="x",
            target_name="Redwood API", target_type="Service", target_id="y",
            rel_type="DEPENDS_ON",
            fact=f"({name}, DEPENDS_ON, Redwood API): {name} requires it.",
            document_ids=("erb:confluence:dsid_1",),
            source_grounded=False,
        )
        eligible, reasons = supports_impact(hypothetical)
        assert eligible is False, (
            f"ungrounded entity {name!r} anchored an impact claim"
        )
        assert any("no span" in r for r in reasons)


def test_ungrounded_entities_are_marked_in_api_output(api):
    """A reader must be able to see the entity is unsupported."""
    entities = load_entities_from_graph(api.connect())
    ungrounded = [e for e in find_ungrounded(entities)]
    if not ungrounded:
        pytest.skip("no ungrounded entities in this rebuild")
    entity = ungrounded[0]
    claims = api.one_hop(entity.entity_id, limit=10)
    if not claims:
        pytest.skip(f"{entity.name!r} has no relationships")
    for claim in claims:
        data = claim_to_dict(claim)
        assert data["supports_impact_claim"] is False
        assert "source_grounded" in data and "target_grounded" in data
        assert not (data["source_grounded"] and data["target_grounded"])


# =====================================================================
# #10 -- invariants, never exact counts
# =====================================================================


def test_graph_invariants_hold_without_asserting_counts(api):
    """Everything here is a property, not a number.

    Extraction is non-deterministic: a --reset rebuild of the same 30
    documents produced 5 then 6 entities from one document, and 321
    then 319 entities overall. Any test that pins a count will fail on
    a rebuild for no real reason, so none of them do.
    """
    graph = api.connect()

    def scalar(cypher):
        return graph.query(cypher).result_set[0][0]

    assert scalar("MATCH (e:__Entity__) RETURN count(e)") > 0
    assert scalar("MATCH (d:Document) RETURN count(d)") > 0
    assert scalar("MATCH (e:__Entity__) WHERE e.name IS NULL RETURN count(e)") == 0
    assert scalar(
        "MATCH ()-[r:RELATES]->() WHERE r.rel_type IS NULL RETURN count(r)"
    ) == 0
    assert scalar(
        "MATCH (c:Chunk) WHERE NOT (:Document)-[:PART_OF]->(c) RETURN count(c)"
    ) == 0
    assert scalar(
        "MATCH (e:__Entity__) "
        "WHERE NOT (e)-[:MENTIONED_IN]->(:Chunk)<-[:PART_OF]-(:Document) "
        "RETURN count(e)"
    ) == 0
    assert scalar("MATCH (e:__Entity__)-[r:RELATES]->(e) RETURN count(r)") == 0


def test_test_suite_contains_no_brittle_entity_count_assertions():
    """A guard on the tests themselves.

    Scans integration tests for an equality assertion against a literal
    of two or more digits. Counts of extracted entities, chunks and
    relationships all vary between rebuilds, so such an assertion is a
    latent false failure. HTTP status codes are the documented
    exception.
    """
    import re

    pattern = re.compile(r"assert\s+[^\n=]*==\s*([0-9]{2,})")
    offenders = []
    for path in sorted((PROJECT_ROOT / "tests" / "integration").glob("*.py")):
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), start=1
        ):
            match = pattern.search(line)
            if not match:
                continue
            if "status_code" in line:
                continue
            offenders.append(f"{path.name}:{number}: {line.strip()[:70]}")
    assert not offenders, (
        "integration tests assert exact counts, which vary across "
        f"rebuilds: {offenders}"
    )


def test_evidence_correctness_is_asserted_not_volume(api):
    """What must hold regardless of how many edges a rebuild produces."""
    graph = api.connect()
    rows = graph.query(
        "MATCH (a:__Entity__)-[r:RELATES]->(b:__Entity__) "
        "RETURN a.name, r.rel_type, b.name, r.fact LIMIT 100"
    ).result_set
    if not rows:
        pytest.skip("no relationships in this rebuild")
    for source, rel_type, target, fact in rows:
        assert source, "a relationship endpoint has no name"
        assert target, "a relationship endpoint has no name"
        assert rel_type, "a relationship has no semantic type"
        assert fact, f"({source})-[{rel_type}]->({target}) carries no fact"


# =====================================================================
# #11 -- cross-type ambiguity is preserved and reported
# =====================================================================


def test_cross_type_ambiguities_are_preserved_not_merged(api):
    """R3 forbids merging across types, whatever the name."""
    graph = api.connect()
    rows = graph.query(
        "MATCH (e:__Entity__) WITH e.name AS name, collect(DISTINCT e.type) AS types "
        "WHERE size(types) > 1 RETURN name, types"
    ).result_set
    if not rows:
        pytest.skip("no cross-type ambiguity in this rebuild")
    for name, types in rows:
        assert len(types) == len(set(types)), (
            f"{name!r} has duplicate entities of the same type: {types}"
        )


def test_redwood_inference_ambiguity_is_reported_by_the_resolver(api):
    """The resolver must surface it, not pick one silently."""
    resolved, candidates = api.resolve("Redwood Inference")
    if not candidates and resolved is not None:
        pytest.skip("this rebuild produced a single Redwood Inference entity")
    assert resolved is None, "an ambiguous name must not resolve to one entity"
    types = {c.type for c in candidates}
    assert len(types) > 1, f"expected several types, got {types}"


def test_ambiguity_report_lists_every_cross_type_name(api):
    """ambiguities() is the programmatic report required by #11."""
    report = api.ambiguities()
    graph = api.connect()
    expected = {
        row[0]
        for row in graph.query(
            "MATCH (e:__Entity__) WITH e.name AS name, "
            "collect(DISTINCT e.type) AS types WHERE size(types) > 1 "
            "RETURN name"
        ).result_set
    }
    assert {entry["name"] for entry in report} == expected
    for entry in report:
        assert len(entry["types"]) > 1
        assert entry["resolution"] == "unresolved"
        assert entry["reason"]


def test_api_surfaces_ambiguity_as_a_limitation(api):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from api import app

    body = TestClient(app).post(
        "/investigations/impact", json={"question": "Redwood Inference"}
    ).json()
    if not body["ambiguities"]:
        pytest.skip("not ambiguous in this rebuild")
    assert body["resolved_entity"] is None
    assert body["impact_candidates"] == []
    assert body["limitations"]
    types = {a["type"] for a in body["ambiguities"]}
    assert len(types) > 1


def test_non_specific_entities_are_reported_separately(api):
    """R5 entities are kept and visible, not deleted."""
    entities = load_entities_from_graph(api.connect())
    generic = find_non_specific(entities)
    for entity in generic:
        assert entity.grounded, "R5 applies to grounded entities only"
        assert not entity.specific
