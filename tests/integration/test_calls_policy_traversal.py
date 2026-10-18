"""The two-hop origin-mapper path, through the real retrieval code.

Graph-backed. Uses the isolated demo graph `CompanyBrainChainDemoV5`
and never writes to it.

What this proves, and what it does not: the offline variant-C policy
retrieves a connected, source-quoted two-hop path through the real
`impact_paths` code. Production still refuses `CALLS`, so the same
query against the production policy returns one-hop paths only. The
offline result is evidence for a policy decision, not a decision.

    python -m pytest tests/integration/test_calls_policy_traversal.py --require-graph
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "scripts"))

from app_config import load_config  # noqa: E402
from retrieval import GraphRetriever, RetrievalError  # noqa: E402

DEMO_GRAPH = "CompanyBrainChainDemoV5"

SOURCE_ID = "release_pipeline__pipeline"
MIDDLE_ID = "origin-mapper__service"
TARGET_ID = "internal_buildkite/jenkins/job-run_apis__data"

HOP1_QUOTE = "new step in release pipeline to call origin-mapper"
HOP2_QUOTE = (
    "origin-mapper microservice (lightweight Go lambda) that merges build "
    "metadata across internal buildkite/jenkins/job-run APIs")


@pytest.fixture(scope="module")
def demo(request):
    falkordb = pytest.importorskip("falkordb")
    config = load_config(require=False)
    try:
        client = falkordb.FalkorDB(
            host=config.falkordb_host, port=config.falkordb_port,
            username=config.falkordb_username,
            password=config.falkordb_password)
        graphs = client.list_graphs()
    except Exception as exc:  # noqa: BLE001
        reason = f"FalkorDB unreachable ({type(exc).__name__})"
        if request.config.getoption("--require-graph"):
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)
    if DEMO_GRAPH not in graphs:
        reason = f"{DEMO_GRAPH} not present; run scripts/run_chain_demo.py"
        if request.config.getoption("--require-graph"):
            pytest.fail(reason, pytrace=False)
        pytest.skip(reason)
    retriever = GraphRetriever(graph_name=DEMO_GRAPH)
    retriever.connect()
    return retriever


def target_path(paths):
    """The release pipeline -> origin-mapper -> APIs path, if present."""
    for path in paths:
        ids = [e["id"] for e in path["entities"]]
        if ids == [SOURCE_ID, MIDDLE_ID, TARGET_ID]:
            return path
    return None


# -- 1. production still refuses CALLS ----------------------------------


def test_production_returns_no_two_hop_path_here(demo):
    paths = demo.impact_paths(SOURCE_ID, hops=3)
    assert paths, "expected at least the one-hop AFFECTS path"
    assert all(p["hops"] == 1 for p in paths), (
        "production must not reach the second hop")
    assert target_path(paths) is None


def test_production_refuses_calls_even_when_asked_directly(demo):
    with pytest.raises(RetrievalError) as exc:
        demo.impact_paths(SOURCE_ID, rel_types=["CALLS"])
    assert "CALLS" in str(exc.value)


def test_an_unknown_policy_name_cannot_be_used(demo):
    from traversal_policy import PolicyError

    with pytest.raises(PolicyError):
        demo.impact_paths(SOURCE_ID, policy="calls_please")


# -- 2 & 3. the offline policy retrieves the connected path -------------


def test_variant_c_returns_the_connected_two_hop_path(demo):
    path = target_path(
        demo.impact_paths(SOURCE_ID, hops=3, policy="eval_calls_variant_c"))
    assert path is not None, "variant C did not return the target path"
    assert path["hops"] == 2
    assert path["supports_impact_claim"] is True


def test_the_path_has_exactly_two_edges_sharing_the_canonical_middle(demo):
    path = target_path(
        demo.impact_paths(SOURCE_ID, hops=3, policy="eval_calls_variant_c"))
    rels = path["relationships"]
    assert len(rels) == 2
    assert [r["rel_type"] for r in rels] == ["CALLS", "DEPENDS_ON"]
    # Both edges meet at one node, and it is the merged canonical one.
    assert rels[0]["target"]["id"] == MIDDLE_ID
    assert rels[1]["source"]["id"] == MIDDLE_ID
    assert rels[0]["target"]["id"] == rels[1]["source"]["id"]
    assert rels[0]["source"]["id"] == SOURCE_ID
    assert rels[1]["target"]["id"] == TARGET_ID


def test_the_middle_node_is_the_merged_entity(demo):
    """The hop-2 edge was extracted from "origin-mapper microservice".
    It reaches the path only because that merged into origin-mapper."""
    rows = demo.connect().query(
        "MATCH (e:__Entity__ {id:$i}) RETURN e.name, e.aliases",
        {"i": MIDDLE_ID}).result_set
    assert rows, f"{MIDDLE_ID} missing"
    name, aliases = rows[0]
    assert name == "origin-mapper"
    assert "origin-mapper microservice" in (aliases or [])
    # The duplicates must not have come back.
    for dead in ("origin-mapper_microservice__service",
                 "origin-mapper_service__service"):
        count = demo.connect().query(
            "MATCH (e:__Entity__ {id:$i}) RETURN count(e)",
            {"i": dead}).result_set[0][0]
        assert count == 0, f"{dead} reappeared"


# -- 4. both quotations, with their evidence identifiers ----------------


def test_both_hops_return_their_source_quotation(demo):
    path = target_path(
        demo.impact_paths(SOURCE_ID, hops=3, policy="eval_calls_variant_c"))
    hop1, hop2 = path["relationships"]
    assert hop1["source_quote"] == HOP1_QUOTE
    assert hop2["source_quote"] == HOP2_QUOTE
    for hop in (hop1, hop2):
        assert hop["quote_chunk_id"], "quote is not tied to a chunk"
        assert hop["provenance"]["document_ids"], "no source document"


def investigate(demo, policy):
    """The full investigation layer, which is what stamps evidence ids.

    `impact_paths` returns quotes but not evidence ids; those are
    attached by `InvestigationService`. Item 4 is therefore only
    answerable here, and this is also the "actual investigation code"
    the end-to-end check calls for.
    """
    from investigation import InvestigationService

    return InvestigationService(demo).investigate(
        "What could break if we change the release pipeline?",
        mode="impact", entity="release pipeline", hops=3, policy=policy)


def test_both_hops_carry_a_stable_evidence_id(demo):
    result = investigate(demo, "eval_calls_variant_c")
    path = target_path(result["impact_paths"])
    assert path is not None
    ids = [r.get("evidence_id") for r in path["relationships"]]
    assert all(ids), f"missing evidence id: {ids}"
    assert len(set(ids)) == 2, "the two hops share an evidence id"
    # Stable across calls: an evidence id a reader cannot re-resolve is
    # not provenance.
    again = target_path(investigate(demo, "eval_calls_variant_c")["impact_paths"])
    assert [r.get("evidence_id") for r in again["relationships"]] == ids


def test_the_investigation_layer_returns_the_path_with_both_quotations(demo):
    """End-to-end through InvestigationService, not raw Cypher."""
    path = target_path(
        investigate(demo, "eval_calls_variant_c")["impact_paths"])
    assert path is not None
    assert path["claim_status"] == "source_backed"
    assert path["all_predicates_verified"] is True
    hop1, hop2 = path["relationships"]
    assert hop1["evidence_passage"] == HOP1_QUOTE
    assert hop2["evidence_passage"] == HOP2_QUOTE
    for hop in (hop1, hop2):
        assert hop["predicate_verified"] is True
        assert hop["predicate_polarity"] == "supported"
        assert hop["evidence_chunk_id"]
        assert hop["evidence_document_title"]


def test_the_investigation_layer_defaults_to_production(demo):
    """No policy argument must behave exactly as it does today."""
    result = investigate(demo, None)
    assert target_path(result["impact_paths"]) is None
    assert all(p["hops"] == 1 for p in result["impact_paths"])


def test_the_quotes_are_verbatim_in_their_cited_chunks(demo):
    path = target_path(
        demo.impact_paths(SOURCE_ID, hops=3, policy="eval_calls_variant_c"))
    for hop in path["relationships"]:
        text = demo.connect().query(
            "MATCH (c:Chunk {id:$i}) RETURN c.text",
            {"i": hop["quote_chunk_id"]}).result_set
        assert text, f"chunk {hop['quote_chunk_id']} missing"
        assert hop["source_quote"] in text[0][0], (
            f"quote not verbatim in its chunk: {hop['source_quote']!r}")


# -- 5 & 6. the policy does not resurrect weak edges --------------------


def test_converging_paths_are_not_impact_claims(demo):
    """Two CALLS edges pointing *into* origin-mapper make the endpoints
    siblings, not a dependency chain. Admitting CALLS must not change
    that, and the direction check is what stops it."""
    paths = demo.impact_paths(SOURCE_ID, hops=3,
                              policy="eval_calls_variant_c")
    converging = [p for p in paths
                  if len(p["relationships"]) == 2
                  and p["relationships"][1]["target"]["id"] == MIDDLE_ID]
    assert converging, "expected the demo graph to contain converging pairs"
    for path in converging:
        assert path["supports_impact_claim"] is False, (
            "a converging pair was reported as an impact path")


def test_related_to_is_still_untraversable_under_the_eval_policy(demo):
    with pytest.raises(RetrievalError):
        demo.impact_paths(SOURCE_ID, rel_types=["RELATED_TO"],
                          policy="eval_calls_variant_c")


# -- 8. nothing protected moved ------------------------------------------


@pytest.mark.parametrize("graph_name,nodes,edges", [
    ("CompanyBrainSmokeTest", 9, 12),
    ("CompanyBrainBenchmark", 573, 1752),
])
def test_protected_graph_counts_are_unchanged(demo, graph_name, nodes, edges):
    graph = GraphRetriever(graph_name=graph_name).connect()
    assert graph.query("MATCH (n) RETURN count(n)").result_set[0][0] == nodes
    assert graph.query(
        "MATCH ()-[r]->() RETURN count(r)").result_set[0][0] == edges


@pytest.mark.parametrize("relpath,digest", [
    ("reports/phase-g2-gold-set.jsonl",
     "2b8716d5"),
    ("reports/phase-g2-dependency-pilot.json",
     "2e4dbe7b"),
])
def test_frozen_artifact_hashes_are_unchanged(relpath, digest):
    path = PROJECT_ROOT / relpath
    if not path.exists():
        pytest.skip(f"{relpath} not present")
    actual = hashlib.sha256(path.read_bytes()).hexdigest()
    assert actual.startswith(digest), f"{relpath} changed: {actual[:16]}"
